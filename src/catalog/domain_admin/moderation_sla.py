from collections import Counter
from django.contrib import admin, messages
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from catalog.models import Place, PlaceChangeAudit
from catalog.services.moderation_queue import allowed_kinds, matches_queue_type, queue_rows
from catalog.services.moderation_sla import policy_hours
from catalog.services.permanent_place_rules import editor_pgettext as pgettext


@require_GET
def queue(request):
    permitted = allowed_kinds(request.user)
    if not permitted:
        raise PermissionDenied
    now = timezone.now()
    from catalog.services.moderation_hub import kind_label
    type_filters = []
    if 'place' in permitted or 'place_revision' in permitted:
        type_filters.append(('place', pgettext("Moderation deadline admin", "Места")))
    if any(kind.endswith('_review') for kind in permitted):
        type_filters.append(('review', pgettext("Moderation deadline admin", "Отзывы")))
    if 'place_revision' in permitted:
        type_filters.append(('proposals', pgettext("Moderation deadline admin", "Предложения")))
        type_filters.extend((kind, kind_label(kind)) for kind in
            ('organization', 'program', 'activity', 'offering_group'))
    if 'affiliation' in permitted:
        type_filters.append(('affiliation', kind_label('affiliation')))
    # Counts describe the destination of each filter, keeping the other filters active.
    params = request.GET
    scope = queue_rows(request.user, {key: params[key] for key in ('status', 'from', 'to') if key in params}, now=now)
    by_type = [row for row in scope if matches_queue_type(row['kind'], row['content_type'], params.get('type'))]
    selected_sla = params.get('sla_status')
    counts = Counter(row['sla'].status for row in by_type)
    by_sla = [row for row in scope if not selected_sla or row['sla'].status == selected_sla]
    rows = [row for row in by_type if not selected_sla or row['sla'].status == selected_sla]
    totals = Counter(row['content_type'] for row in by_sla)
    totals['proposals'] = sum(totals[kind] for kind in ('organization', 'program', 'activity', 'offering_group'))
    type_chips = [('', pgettext("Moderation deadline admin", "Все"), len(by_sla))]
    type_chips.extend((kind, label, totals[kind]) for kind, label in type_filters
                      if kind in {'place', 'review', 'proposals', 'affiliation'})
    statuses = [('', pgettext("Moderation deadline admin", "Все")), ('pending', pgettext(
        "Moderation deadline admin",
        "На модерации",
    )),
        ('needs_changes', pgettext("Moderation deadline admin", "Нужна доработка")),
        ('approved', pgettext("Moderation deadline admin", "Одобрено")), ('rejected', pgettext(
            "Moderation deadline admin",
            "Отклонено",
        ))]
    sla_statuses = [('', pgettext("Moderation deadline admin", "Все")), ('fresh', pgettext("Moderation deadline admin", "В норме")),
        ('warning', pgettext("Moderation deadline admin", "Скоро срок")), ('critical', pgettext(
            "Moderation deadline admin",
            "Критично",
        )),
        ('breached', pgettext("Moderation deadline admin", "Просрочено")),
        ('paused', pgettext("Moderation deadline admin", "Пауза")), ('completed', pgettext(
            "Moderation deadline admin",
            "Рассмотрено",
        )),
        ('unconfigured', pgettext("Moderation deadline admin", "Срок не задан"))]
    kinds = {'place': pgettext("Moderation deadline admin", "Место"), 'place_revision': pgettext(
        "Moderation deadline admin",
        "Правки места",
    ),
        'place_review': pgettext("Moderation deadline admin", "Отзыв о месте"), 'site_review': pgettext(
            "Moderation deadline admin",
            "Отзыв о сайте",
        ),
        'specialist_review': pgettext("Moderation deadline admin", "Отзыв о специалисте"),
        'activity_review': pgettext("Moderation deadline admin", "Отзыв о занятии"),
        'event_review': pgettext("Moderation deadline admin", "Отзыв о мероприятии"),
        **{kind + '_revision': kind_label(kind) for kind in ('organization', 'program', 'activity', 'offering_group')},
        'affiliation': pgettext("Moderation deadline admin", "Информационная связь")}
    for row in rows:
        row['kind_label'] = kinds[row['kind']]
        row['status_label'] = dict(statuses).get(row['status'], row['status'])
        row['sla_label'] = dict(sla_statuses).get(row['sla'].status, row['sla'].status)
    return TemplateResponse(request, 'admin/moderation_sla.html', {
        **admin.site.each_context(request), 'title': pgettext("Moderation deadline admin", "Сроки модерации"),
        'page': Paginator(rows, 50).get_page(request.GET.get('page')), 'counts': dict(counts),
        'statuses': statuses[1:] + [('all', statuses[0][1])], 'sla_statuses': sla_statuses,
        'type_filters': type_filters, 'type_chips': type_chips,
        'places_count': totals['place'], 'reviews_count': totals['review'],
        'proposals_count': totals['proposals'], 'links_count': totals['affiliation'], 'params': params,
        'policy_limits': [(label, policy_hours(kind)) for kind, label in type_filters
                          if kind in {'place', 'review'}],
        'backlog_warning': bool(settings.MODERATION_QUEUE_BACKLOG_THRESHOLD and sum(row['status'] == 'pending' for row in rows) > settings.MODERATION_QUEUE_BACKLOG_THRESHOLD),
        'copy': {
            'type': pgettext("Moderation deadline admin", "Тип"), 'status': pgettext("Moderation deadline admin", "Статус"),
            'material': pgettext("Moderation deadline admin", "Материал"), 'received': pgettext(
                "Moderation deadline admin",
                "Поступило",
            ),
            'age': pgettext("Moderation deadline admin", "Часов на проверке"), 'deadline': pgettext(
                "Moderation deadline admin",
                "Дедлайн",
            ),
            'remaining': pgettext("Moderation deadline admin", "Осталось часов"), 'filter': pgettext(
                "Moderation deadline admin",
                "Применить",
            ),
            'places': pgettext("Moderation deadline admin", "Места"), 'reviews': pgettext("Moderation deadline admin", "Отзывы"),
            'proposals': pgettext("Moderation deadline admin", "Предложения"), 'links': pgettext(
                "Moderation deadline admin",
                "Связи",
            ),
            'all': pgettext("Moderation deadline admin", "Все"), 'from': pgettext("Moderation deadline admin", "С даты"), 'to': pgettext(
                "Moderation deadline admin",
                "По дату",
            ),
            'empty': pgettext("Moderation deadline admin", "В этой очереди нет материалов."),
            'note': pgettext(
                "Moderation deadline admin",
                "Календарное время. SLA — срок рассмотрения, не обещание публикации. На доработке отсчёт "
                "приостановлен; повторная отправка начинает новый срок.",
            ),
            'reason': pgettext("Moderation deadline admin", "Что нужно исправить"),
            'needs_changes': pgettext("Moderation deadline admin", "На доработку"),
            'estimated': pgettext("Moderation deadline admin", "Дата приблизительная"),
            'hours_unit': pgettext("Moderation deadline admin", "ч"),
            'no_deadline': pgettext("Moderation deadline admin", "Срок не задан"),
            'backlog': pgettext(
                "Moderation deadline admin",
                "Превышен порог необработанных заявок.",
            ),
        },
    })


@require_POST
@transaction.atomic
def needs_changes(request, place_id):
    if 'place' not in allowed_kinds(request.user):
        raise PermissionDenied
    reason = request.POST.get('reason', '').strip()
    if not reason:
        return HttpResponseBadRequest('A reason is required.')
    place = get_object_or_404(Place.objects.select_for_update().filter(status='pending', deleted_at__isnull=True), pk=place_id)
    if getattr(place, 'volunteer_revision', None) and place.volunteer_revision.status != 'approved':
        raise PermissionDenied  # Use version-protected volunteer review, not live Place.
    old_reason = place.rejection_reason
    place.status = 'needs_changes'
    place.is_active = False
    place.rejection_reason = reason
    place.moderated_by = request.user
    place.save(update_fields=['status', 'is_active', 'rejection_reason', 'moderated_by'])
    from catalog.repositories.django_repositories import DjangoPlaceChangeAuditRepository
    DjangoPlaceChangeAuditRepository().create_entries(place=place, changed_by=request.user,
        source=PlaceChangeAudit.SOURCE_ADMIN, changes={'status': ('pending', 'needs_changes'), 'rejection_reason': (old_reason, reason)})
    messages.success(request, pgettext("Moderation deadline admin", "Отправлено на доработку."))
    return redirect('admin:moderation_sla')


_base_urls = admin.site.get_urls
def get_urls():
    return [path('moderation-sla/', admin.site.admin_view(queue), name='moderation_sla'),
            path('moderation-sla/place/<int:place_id>/needs-changes/', admin.site.admin_view(needs_changes), name='moderation_needs_changes')] + _base_urls()
admin.site.get_urls = get_urls
