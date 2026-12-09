"""Person-only workspace, explicit organization consent and dedicated reviews.

All nested IDs are bound to their route parent before domain services execute.
GET never mutates; POST relies on Django's CSRF middleware. Private documents
and person contacts never enter the organization workspace context.
"""
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.http import Http404, HttpResponseNotAllowed, HttpResponseNotFound, FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from django.utils.translation import gettext as _, get_language, override, pgettext, pgettext_lazy

from catalog.models import Organization, Specialist, SpecialistDocument, SpecialistProposalDocument, SpecialistProposalDraft
from catalog.models.specialist_domain import SpecialistClaim, SpecialistEmployment
from catalog.services import specialist_documents, specialist_domain
from catalog.services import specialist_profile_revisions
from catalog.services.features import require_specialists_section_enabled
from catalog.services.owner_specialist_use_cases import save_owner_specialist_profile
from catalog.specialist_forms import EmploymentProposalForm, SpecialistDocumentUploadForm, SpecialistPhotoForm


SPECIALIZATION_GROUPS = [
    {
        'id': 'psychology',
        'icon': 'psychology',
        'title': pgettext_lazy("Specialist specialization picker", "Психология и развитие"),
        'codes': [
            ('child_psychologist', pgettext_lazy(
                "Specialist specialization picker", "Дошкольный и школьный возраст",
            )),
            ('psychologist', pgettext_lazy("Specialist specialization picker", "Подростки, взрослые, семья")),
            ('sports_psychologist', pgettext_lazy("Specialist specialization picker", "Спорт и мотивация")),
            ('early_development_specialist', pgettext_lazy(
                "Specialist specialization picker", "Раннее развитие до 4 лет",
            )),
            ('career_guidance_specialist', pgettext_lazy(
                "Specialist specialization picker", "Выбор профессии и вуза",
            )),
        ],
    },
    {
        'id': 'speech_correction',
        'icon': 'record_voice_over',
        'title': pgettext_lazy("Specialist specialization picker", "Речь и коррекция"),
        'codes': [
            ('speech_therapist', pgettext_lazy(
                "Specialist specialization picker", "Постановка звуков и запуск речи",
            )),
            ('pathologist', pgettext_lazy("Specialist specialization picker", "Развитие познавательных навыков")),
            ('sensory_integration', pgettext_lazy(
                "Specialist specialization picker", "Сенсорные стимулы и моторика",
            )),
        ],
    },
    {
        'id': 'health_rehab',
        'icon': 'medical_services',
        'title': pgettext_lazy("Specialist specialization picker", "Здоровье и реабилитация"),
        'codes': [
            ('pediatrician', pgettext_lazy("Specialist specialization picker", "Здоровье и профилактика")),
            ('neuropediatrician', pgettext_lazy("Specialist specialization picker", "Нервная система и развитие")),
            ('physiotherapist', pgettext_lazy("Specialist specialization picker", "Физиотерапия и процедуры")),
            ('rehab_specialist', pgettext_lazy("Specialist specialization picker", "Комплексное восстановление")),
            ('physical_rehab_specialist', pgettext_lazy(
                "Specialist specialization picker", "ЛФК и двигательная терапия",
            )),
            ('posture_correction_specialist', pgettext_lazy(
                "Specialist specialization picker", "Коррекция осанки и стоп",
            )),
        ],
    },
    {
        'id': 'education_languages',
        'icon': 'menu_book',
        'title': pgettext_lazy("Specialist specialization picker", "Обучение и подготовка"),
        'codes': [
            ('school_prep_teacher', pgettext_lazy("Specialist specialization picker", "Счёт, чтение, моторика")),
            ('primary_teacher', pgettext_lazy("Specialist specialization picker", "1–4 классы, сопровождение")),
            ('tutor', pgettext_lazy("Specialist specialization picker", "Школьные предметы")),
            ('math_tutor', pgettext_lazy("Specialist specialization picker", "Математика и логика")),
            ('exam_prep_tutor', pgettext_lazy(
                "Specialist specialization picker", "Выпускные и вступительные экзамены",
            )),
            ('azerbaijani_teacher', pgettext_lazy(
                "Specialist specialization picker", "Грамматика и разговорная речь",
            )),
            ('russian_teacher', pgettext_lazy("Specialist specialization picker", "Грамматика и литература")),
            ('english_teacher', pgettext_lazy(
                "Specialist specialization picker", "Международные стандарты и разговорный",
            )),
        ],
    },
    {
        'id': 'creative_sports_tech',
        'icon': 'palette',
        'title': pgettext_lazy("Specialist specialization picker", "Творчество, IT и спорт"),
        'codes': [
            ('music_teacher', pgettext_lazy("Specialist specialization picker", "Вокал и музыкальные инструменты")),
            ('drawing_teacher', pgettext_lazy("Specialist specialization picker", "Живопись и графика")),
            ('acting_teacher', pgettext_lazy("Specialist specialization picker", "Сценическая речь и уверенность")),
            ('programming_mentor', pgettext_lazy("Specialist specialization picker", "Кодинг и разработка игр")),
            ('robotics_teacher', pgettext_lazy("Specialist specialization picker", "Конструирование и схемотехника")),
            ('sports_coach', pgettext_lazy("Specialist specialization picker", "Секции и виды спорта")),
            ('personal_trainer', pgettext_lazy("Specialist specialization picker", "Индивидуальные тренировки")),
        ],
    },
]


def _build_grouped_specializations(form, lang='ru'):
    from catalog.services.specialist_subjects import SUBJECTS
    specs_by_id = {s.pk: s for s in form.fields['specializations'].queryset}
    subwidgets_by_code = {}
    for sub in form['specializations']:
        pk = sub.data['value'].value
        spec = specs_by_id.get(pk)
        if spec and spec.code not in SUBJECTS:
            subwidgets_by_code[spec.code] = (sub, spec)

    groups = []
    used_codes = set()
    with override(lang if lang in ('az', 'ru', 'en') else 'ru'):
        for grp in SPECIALIZATION_GROUPS:
            items = []
            for code, hint in grp['codes']:
                entry = subwidgets_by_code.get(code)
                if entry:
                    sub, spec = entry
                    items.append({
                        'subwidget': sub,
                        'spec': spec,
                        'code': code,
                        'hint': str(hint),
                        'name': spec.name_i18n(lang),
                    })
                    used_codes.add(code)
            if items:
                items.sort(key=lambda item: {'tutor': 0, 'exam_prep_tutor': 1}.get(item['code'], 2))
                groups.append({
                    'id': grp['id'],
                    'icon': grp['icon'],
                    'title': str(grp['title']),
                    'items': items,
                })

        remaining_codes = set(subwidgets_by_code.keys()) - used_codes
        if remaining_codes:
            groups.append({
                'id': 'other',
                'icon': 'category',
                'title': pgettext("Specialist specialization picker", "Другие направления"),
                'items': [
                    {
                        'subwidget': subwidgets_by_code[c][0],
                        'spec': subwidgets_by_code[c][1],
                        'code': c,
                        'hint': '',
                        'name': subwidgets_by_code[c][1].name_i18n(lang),
                    }
                    for c in sorted(remaining_codes)
                ],
            })
    groups.sort(key=lambda group: group['id'] != 'education_languages')
    return groups


def workspace(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        require_specialists_section_enabled()
        if request.method not in ('GET', 'POST'):
            return HttpResponseNotAllowed(['GET', 'POST'])
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), login_url='account_login')
        try:
            request.specialist_actor = specialist_domain.require_actor(request.user)
            return view(request, *args, **kwargs)
        except (PermissionDenied, PermissionError, ObjectDoesNotExist):
            raise Http404
    return wrapped


def _person(request, pk):
    person = get_object_or_404(Specialist, pk=pk)
    specialist_domain.require_person(request.specialist_actor, person)
    return person


def _organization(request, org_id):
    return get_object_or_404(Organization, pk=org_id, owner=request.specialist_actor,
                             archived_at__isnull=True)


def _claim_reviewer(actor):
    try:
        specialist_domain._reviewer(actor)
        return True
    except PermissionDenied:
        return False


def document_version(document):
    return '%s|%s|%s|%s' % (document.status, int(document.is_published),
                        document.opted_in_at.isoformat() if document.opted_in_at else '',
                        document.specialist.updated_at.isoformat())


def _current_document(document, token):
    if not token or token != document_version(document):
        raise ValidationError(_("Запись изменилась. Обновите страницу."), code='stale_version')


def _explicit_choice(value):
    if value not in ('true', 'false'):
        raise ValidationError(_("Выберите доступ к документу."))
    return value == 'true'


def _posted_id(request, key):
    value = request.POST.get(key, '')
    # Only this input boundary catches malformed integers; unrelated domain
    # errors must remain observable. Avoid oversized IDs before SQL coercion.
    if not value.isascii() or not value.isdecimal() or len(value) > 18 or int(value) < 1:
        raise Http404
    return int(value)


def _error_context(exc):
    message = (_("Запись изменилась. Обновите страницу.") if _error_status(exc) == 409
               else _("Не удалось выполнить действие. Проверьте данные и права доступа."))
    return {'errors': [message], 'error_message': message, 'error': message}


def _error_status(exc):
    return 409 if getattr(exc, 'code', '') in ('stale_version', 'claim_conflict', 'consent_conflict', 'employment_conflict') else 400


def _context(request, *, mode, specialist=None, organization=None, **extra):
    actor = request.specialist_actor
    context = {'recovery_actor':actor.pk,'clear_specialist_recovery':request.session.pop('specialist_saved_recovery',[]),
               'workspace_mode': mode, 'specialist': specialist, 'organization': organization,
               'specialist_account_section': mode != 'organization',
               'can_review_claims': _claim_reviewer(actor),
               'can_review_documents': specialist_documents.can_review_documents(actor),
               'google_maps_api_key': getattr(settings, 'GOOGLE_MAPS_API_KEY', '')}
    person_access = specialist and specialist_documents.is_person(actor, specialist)
    context['can_manage_specialist'] = bool(person_access)
    if person_access and mode in ('profile', 'invitations', 'certificates'):
        context['active_practice_locations'] = list(specialist.practice_locations.filter(is_active=True)
            .select_related('place', 'region').order_by('pk'))
        context['practice_history'] = list(specialist.practice_locations.filter(is_active=False)
            .select_related('place', 'region').order_by('pk'))
    context.update(extra)
    if mode == 'profile':
        draft = extra.get('proposal_draft')
        revision = extra.get('profile_revision')
        saved_photo = extra['form'].initial.get('photo')
        context['clear_portrait'] = bool(extra['form'].data.get('photo-clear'))
        if revision and revision.photo:
            context['portrait_url'] = reverse('specialist_workspace_revision_photo', args=[specialist.pk])
        elif draft and draft.photo:
            context['portrait_url'] = reverse('specialist_proposal_photo', args=[draft.pk])
        elif saved_photo and not (draft and draft.payload.get('photo-clear')):
            context['portrait_url'] = saved_photo.url
        from catalog.forms import _PHONE_RE
        from catalog.forms_specialist_locations import BasePracticeLocationFormSet
        from catalog.forms_specialist_pricing import PACKAGE_PERIODS
        from catalog.services.specialist_formats import legacy_format_codes
        context['specialist_readiness_rules'] = {
            'lesson_types': [code for code, _label in Specialist.LESSON_TYPE_CHOICES],
            'package_periods': list(PACKAGE_PERIODS),
            'location_required_formats': list(BasePracticeLocationFormSet.location_required_formats),
            'visit_required_format': 'visit',
            'legacy_session_formats': {value: list(legacy_format_codes(value)) for value in (*dict(Specialist.FORMAT_CHOICES), 'in_person')},
            'location_required_fields': ['region'],
            'location_identity_fields': ['place', 'address'],
            'phone_pattern': _PHONE_RE.pattern,
            'phone_min_digits': 7,
            'phone_max_digits': 15,
        }
    return context


def _employment_cards(items, actor, side):
    today = timezone.localdate()
    result = list(items.select_related('specialist', 'organization').prefetch_related('history')
                  .order_by('-start_date', '-pk'))
    action_labels = {'proposed': _("Предложение отправлено"), 'person_confirmed': _("Согласие специалиста"),
                     'organization_confirmed': _("Согласие организации"), 'cancelled': _("Участие отменено")}
    for item in result:
        for event in item.history.all():
            event.action_label = action_labels.get(event.action, _("Сведения обновлены"))
        parties_current = (item.organization.archived_at is None
            and item.person_user_id == item.specialist.verified_person_user_id
            and item.specialist.person_verified_at is not None
            and item.organization_owner_id == item.organization.owner_id
            and item.organization_ownership_version == item.organization.ownership_version)
        item.can_confirm = bool(parties_current and item.status == SpecialistEmployment.PENDING
            and not getattr(item, side + '_confirmed_at'))
        item.can_confirm_person = item.can_confirm if side == 'person' else False
        item.can_confirm_organization = item.can_confirm if side == 'organization' else False
        item.can_cancel = item.status != SpecialistEmployment.CANCELLED
        if item.status == SpecialistEmployment.CANCELLED or (item.end_date and item.end_date < today):
            item.temporal_state = 'history'
        elif item.status == SpecialistEmployment.PENDING or not parties_current:
            item.temporal_state = 'pending'
        elif item.start_date > today:
            item.temporal_state = 'future'
        else:
            item.temporal_state = 'current'
    return result


def _profiles_missing_photo_for(actor):
    self_applications = SpecialistProposalDraft.objects.filter(
        actor=actor, submitted_at__isnull=False, payload__profile_subject__0='self',
    ).values('submitted_specialist_id')
    confirmed = Q(verified_person_user=actor, person_verified_at__isnull=False,
                  status__in=[Specialist.STATUS_PENDING, Specialist.STATUS_PUBLISHED])
    waiting = Q(pk__in=self_applications, created_by=actor, verified_person_user__isnull=True,
                status=Specialist.STATUS_PENDING, person_claims__applicant=actor,
                person_claims__status=SpecialistClaim.PENDING)
    return Specialist.objects.filter(Q(photo='') | Q(photo__isnull=True)).filter(confirmed | waiting)


@workspace
def specialist_workspace_add_photo(request, pk):
    actor = request.specialist_actor
    form = SpecialistPhotoForm(request.POST if request.method == 'POST' else None,
                              request.FILES if request.method == 'POST' else None)
    status = 200
    if request.method == 'POST':
        with transaction.atomic():
            specialist_domain.lock_actor(actor)
            person = get_object_or_404(Specialist.objects.select_for_update(), pk=pk)
            if not _profiles_missing_photo_for(actor).filter(pk=pk).exists():
                raise Http404
            if request.POST.get('profile_status') != person.status:
                form.add_error(None, _('Запись изменилась. Обновите страницу.'))
                status = 409
            elif specialist_profile_revisions.current_revision(person, actor, lock=True):
                form.add_error(None, _('Запись изменилась. Обновите страницу.'))
                status = 409
            elif form.is_valid():
                if specialist_profile_revisions.is_live(person):
                    specialist_profile_revisions.submit_missing_portrait(
                        person=person, actor=actor, photo=form.cleaned_data['photo'])
                else:
                    person.photo = form.cleaned_data['photo']
                    person.status = Specialist.STATUS_PENDING
                    person.save(update_fields=['photo', 'status', 'updated_at'])
                messages.success(request, _('Фотография добавлена в анкету.'))
                return redirect('specialist_workspace_index')
            else:
                status = 400
    else:
        person = get_object_or_404(_profiles_missing_photo_for(actor).distinct(), pk=pk)
        if specialist_profile_revisions.current_revision(person, actor):
            return redirect(reverse('specialist_workspace_profile', args=[pk]) + '#specialist-portrait')
    return render(request, 'pages/specialist_workspace.html', _context(
        request, mode='add_photo', specialist=person, form=form), status=status)


@workspace
def specialist_workspace_index(request):
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])
    actor = request.specialist_actor
    claim_review = _claim_reviewer(actor)
    document_review = specialist_documents.can_review_documents(actor)
    review_ids = set()
    if claim_review:
        review_ids.update(SpecialistClaim.objects.filter(status=SpecialistClaim.PENDING)
                          .values_list('specialist_id', flat=True))
    if document_review:
        review_ids.update(SpecialistDocument.objects.filter(status=SpecialistDocument.STATUS_PENDING)
                          .values_list('specialist_id', flat=True))
    my_specialist = Specialist.objects.filter(verified_person_user=actor, person_verified_at__isnull=False).first()
    if my_specialist:
        revision = specialist_profile_revisions.current_revision(my_specialist, actor)
        my_specialist.pending_qualifications = specialist_documents.documents_for_current_person(my_specialist).filter(
            status=SpecialistDocument.STATUS_PENDING,
            document_type__in=[SpecialistDocument.TYPE_DIPLOMA, SpecialistDocument.TYPE_CERTIFICATE],
        ).order_by('pk').values_list('name', flat=True)
    working_proposals = SpecialistProposalDraft.objects.filter(actor=actor, submitted_at__isnull=True).select_related('submitted_specialist').order_by('-updated_at')
    returned_ids = {draft.submitted_specialist_id for draft in working_proposals if draft.submitted_specialist_id}
    latest_claims = {}
    for claim in SpecialistClaim.objects.filter(applicant=actor).select_related('specialist').order_by('-pk'):
        if my_specialist and claim.specialist_id == my_specialist.pk:
            continue
        if claim.specialist_id in returned_ids:
            continue
        claim.status_label = _claim_status(claim.status)
        latest_claims.setdefault(claim.specialist_id, claim)
    claims = list(latest_claims.values())
    waiting_claims = {claim.specialist_id: claim for claim in claims if claim.status == SpecialistClaim.PENDING}
    for claim in waiting_claims.values():
        claim.staged_qualifications = []
    staged = SpecialistProposalDocument.objects.filter(
        draft__actor=actor, draft__submitted_at__isnull=False, draft__submitted_specialist_id__in=waiting_claims,
    ).values_list('draft__submitted_specialist_id', 'name')
    for person_id, document_name in staged:
        waiting_claims[person_id].staged_qualifications.append(document_name)
    proposals = Specialist.objects.filter(created_by=actor, verified_person_user__isnull=True).exclude(
        pk__in=[claim.specialist_id for claim in claims] + list(returned_ids)).order_by('-pk')
    if not (my_specialist or working_proposals.exists() or claims or proposals.exists() or review_ids):
        return redirect('account_dashboard')
    visible_profiles = [claim.specialist for claim in claims] + list(proposals)
    if my_specialist:
        visible_profiles.append(my_specialist)
    pending_profiles = [person for person in visible_profiles if person.status == Specialist.STATUS_PENDING]
    submitted_dates = dict(SpecialistProposalDraft.objects.filter(
        actor=actor, submitted_specialist_id__in=[person.pk for person in pending_profiles],
        submitted_at__isnull=False,
    ).order_by().values('submitted_specialist_id').annotate(last_sent=Max('submitted_at'))
     .values_list('submitted_specialist_id', 'last_sent'))
    for person in pending_profiles:
        person.application_submitted_at = submitted_dates.get(person.pk)
    rejected_ids = [claim.specialist_id for claim in claims if claim.specialist.status == Specialist.STATUS_REJECTED]
    rejected_ids += [person.pk for person in proposals if person.status == Specialist.STATUS_REJECTED]
    reopen_ids = set(SpecialistProposalDraft.objects.filter(
        actor=actor, submitted_specialist_id__in=rejected_ids,
        submitted_specialist__created_by=actor).values_list('submitted_specialist_id', flat=True))
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='index',
        working_proposals=working_proposals, my_specialist=my_specialist,
        profile_revision=revision if my_specialist else None,
        missing_photo_ids=set(_profiles_missing_photo_for(actor).values_list('pk', flat=True)),
        proposals=proposals, claims=claims, reopen_ids=reopen_ids,
        review_profiles=Specialist.objects.filter(pk__in=review_ids).only('pk', 'name').order_by('pk'),
        owned_organizations=Organization.objects.filter(owner=actor, archived_at__isnull=True).order_by('pk')))


def _self_profile_entry(actor):
    if Specialist.objects.filter(verified_person_user=actor, person_verified_at__isnull=False).exists():
        return redirect('specialist_workspace_index')

    # A personal entry must not resume a proposal made for someone else.
    applications = list(SpecialistProposalDraft.objects.filter(
        Q(submitted_at__isnull=True, submitted_specialist__isnull=True) |
        Q(submitted_specialist__created_by=actor, submitted_specialist__verified_person_user__isnull=True),
        actor=actor, payload__profile_subject__0='self',
    ).select_related('submitted_specialist').only('pk', 'submitted_at', 'submitted_specialist__status')[:2])
    claims = SpecialistClaim.objects.filter(applicant=actor)
    if len(applications) == 1:
        draft = applications[0]
        editable = not draft.submitted_at and (
            not draft.submitted_specialist_id or draft.submitted_specialist.status == Specialist.STATUS_DRAFT)
        if editable and not claims.exclude(specialist_id=draft.submitted_specialist_id).exists():
            return redirect('specialist_workspace_proposal_resume', draft_id=draft.pk)
    if applications or claims.exists():
        return redirect('specialist_workspace_index')
    return redirect('specialist_workspace_proposal')


@workspace
def specialist_workspace_profile(request, pk=None):
    if pk is None and request.method == 'GET':
        if request.GET.get('fresh') == '1':
            return redirect('specialist_workspace_proposal')
        return _self_profile_entry(request.specialist_actor)
    person = _person(request, pk) if pk is not None else None
    actor = request.specialist_actor
    revision = specialist_profile_revisions.current_revision(person, actor) if person else None
    status = 200
    posting = request.method == 'POST'
    draft_only = posting and request.POST.get('form_action') == 'save_draft'
    form = specialist_profile_revisions.profile_form(
        person=person, actor=actor, revision=revision, submit=posting and not draft_only,
        data=request.POST if posting else None, files=request.FILES if posting else None,
    )
    posted_version = request.POST.get('expected_updated_at', request.POST.get('profile_version', ''))
    if request.method == 'POST':
        try:
            result = save_owner_specialist_profile(user=actor, form=form,
                draft_save_only=draft_only, expected_updated_at=posted_version if person else None)
            if result.ok:
                request.session['specialist_saved_recovery']=[f'profile-{result.specialist.pk}']
                return redirect('specialist_workspace_profile' if person else 'specialist_workspace_claims',
                                pk=result.specialist.pk)
            form = result.form or form
            status = 400
        except ValidationError as exc:
            form.add_error(None, exc)
            status = _error_status(exc)
            if status == 409 and person:
                person.refresh_from_db()
                revision = specialist_profile_revisions.current_revision(person, actor)
                form.initial['photo'] = person.photo
                if revision:
                    specialist_profile_revisions.set_revision_photo(form, revision)
    lang = (get_language() or 'az').split('-')[0]
    grouped_specializations = _build_grouped_specializations(form, lang=lang)
    server_version = specialist_profile_revisions.profile_version(person, revision) if person else ''
    form_version = posted_version if status == 409 else server_version
    return render(request, 'pages/owner_specialist_create.html', _context(request, mode='profile',
        specialist=person, form=form, locations=form.locations, profile_revision=revision,
        revision_base_changed=bool(revision and revision.base_updated_at != person.updated_at),
        recovery_actor=actor.pk, recovery_entity=f'profile-{person.pk}' if person else 'legacy',
        recovery_version=form_version, recovery_server_version=server_version,
        server_saved_at=revision.updated_at if revision else person.updated_at if person else None,
        profile_version=form_version,
        specializations=form.fields['specializations'].queryset,
        grouped_specializations=grouped_specializations,
        is_proposal=person is None), status=status)


@workspace
@require_safe
def specialist_workspace_revision_photo(request, pk):
    person = _person(request, pk)
    revision = specialist_profile_revisions.current_revision(person, request.specialist_actor)
    return specialist_profile_revisions.portrait_response(revision)


@workspace
def specialist_workspace_claims(request, pk):
    person = get_object_or_404(Specialist, pk=pk)
    actor = request.specialist_actor
    # An integer URL is not evidence that a private person's name may be read.
    # Own proposals and existing requests remain reachable after moderation.
    if not ((person.status == Specialist.STATUS_PUBLISHED and person.is_active)
            or person.created_by_id == actor.pk
            or specialist_documents.is_person(actor, person)
            or person.person_claims.filter(applicant=actor).exists()
            or _claim_reviewer(actor)):
        raise Http404
    error = {}; status = 200
    if request.method == 'POST':
        try:
            if request.POST.get('action') == 'request':
                specialist_domain.request_claim(actor=actor, specialist_id=person.pk)
            elif request.POST.get('action') == 'withdraw':
                item = get_object_or_404(SpecialistClaim, pk=_posted_id(request, 'claim_id'),
                    specialist=person, applicant=actor)
                specialist_domain.withdraw_claim(actor=actor, claim_id=item.pk,
                    expected_version=request.POST.get('expected_version'))
            else:
                raise ValidationError(_("Неизвестное действие."))
            return redirect('specialist_workspace_claims', pk=person.pk)
        except ValidationError as exc:
            error = _error_context(exc); status = _error_status(exc)
    claims = list(SpecialistClaim.objects.filter(specialist=person, applicant=actor).order_by('-pk'))
    for item in claims:
        item.can_withdraw = item.status == SpecialistClaim.PENDING
        item.status_label = _claim_status(item.status)
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='claims',
        specialist=person, claims=claims,
        can_request_claim=not person.verified_person_user_id and not any(c.can_withdraw for c in claims),
        **error), status=status)


def _employment_action(request, item, side):
    action = request.POST.get('action')
    if action == 'confirm':
        specialist_domain.confirm_employment(actor=request.specialist_actor, employment_id=item.pk,
            side=side, expected_version=request.POST.get('expected_version'))
    elif action == 'cancel':
        specialist_domain.cancel_employment(actor=request.specialist_actor, employment_id=item.pk,
            expected_version=request.POST.get('expected_version'))
    else:
        raise ValidationError(_("Неизвестное действие."))


@workspace
def specialist_workspace_invitations(request, pk):
    person = _person(request, pk)
    error = {}; status = 200
    if request.method == 'POST':
        item = get_object_or_404(SpecialistEmployment, pk=_posted_id(request, 'employment_id'), specialist=person)
        try:
            _employment_action(request, item, 'person')
            return redirect('specialist_workspace_invitations', pk=person.pk)
        except ValidationError as exc:
            error = _error_context(exc); status = _error_status(exc)
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='invitations',
        specialist=person, employments=_employment_cards(person.employment_links.all(),
            request.specialist_actor, 'person'), **error), status=status)


@workspace
def organization_specialists(request, org_id):
    org = _organization(request, org_id)
    action = request.POST.get('action') if request.method == 'POST' else None
    form = EmploymentProposalForm(request.POST if action == 'propose' else None)
    error = {}; status = 200
    if request.method == 'POST':
        try:
            if action == 'propose':
                if not form.is_valid():
                    status = 400
                else:
                    data = form.cleaned_data
                    specialist_domain.propose_employment(actor=request.specialist_actor,
                        specialist_id=data['specialist'].pk, organization_id=org.pk,
                        role=data['role'], start_date=data['start_date'], end_date=data['end_date'])
                    return redirect('organization_specialists', org_id=org.pk)
            else:
                item = get_object_or_404(SpecialistEmployment, pk=_posted_id(request, 'employment_id'), organization=org)
                _employment_action(request, item, 'organization')
                return redirect('organization_specialists', org_id=org.pk)
        except ValidationError as exc:
            error = _error_context(exc); status = _error_status(exc)
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='organization',
        organization=org, employment_form=form, employments=_employment_cards(org.specialist_employments.all(),
            request.specialist_actor, 'organization'), **error), status=status)


def _document_cards(items, actor, person_choice=False):
    documents = list(items.select_related('specialist', 'specialist__verified_person_user').order_by('-pk'))
    for doc in documents:
        doc.version_token = document_version(doc)
        doc.can_publish_choice = person_choice and doc.document_type != SpecialistDocument.TYPE_IDENTITY
        doc.can_download = specialist_documents.can_download_document(actor, doc)
    return documents


@workspace
def specialist_workspace_certificates(request, pk):
    person = _person(request, pk)
    actor = request.specialist_actor
    action = request.POST.get('action') if request.method == 'POST' else None
    form = SpecialistDocumentUploadForm(request.POST if action == 'upload' else None,
        request.FILES if action == 'upload' else None)
    error = {}; status = 200
    if request.method == 'POST':
        try:
            if action == 'upload':
                if not form.is_valid():
                    status = 400
                else:
                    data = form.cleaned_data
                    with transaction.atomic():
                        doc = specialist_documents.upload_document(actor=actor, specialist_id=person.pk,
                            uploaded_file=data['file'], document_type=data['document_type'], name=data['name'])
                        if data['publish']:
                            specialist_documents.set_document_public_choice(actor=actor, document_id=doc.pk, publish=True)
                    return redirect('specialist_workspace_certificates', pk=person.pk)
            elif action == 'choice':
                # Lock users -> person -> document consistently with stage24 services.
                with transaction.atomic():
                    locked_actor = specialist_domain.lock_actor(actor)
                    locked_person = Specialist.objects.select_for_update().get(pk=person.pk)
                    specialist_domain.require_person(locked_actor, locked_person)
                    doc = get_object_or_404(specialist_documents.documents_for_current_person(locked_person).select_for_update(),
                        pk=_posted_id(request, 'document_id'))
                    _current_document(doc, request.POST.get('document_version'))
                    specialist_documents.set_document_public_choice(actor=locked_actor,
                        document_id=doc.pk, publish=_explicit_choice(request.POST.get('publish')))
                return redirect('specialist_workspace_certificates', pk=person.pk)
            else:
                raise ValidationError(_("Неизвестное действие."))
        except ValidationError as exc:
            if action == 'upload' and getattr(exc, 'code', '') == 'invalid_document':
                form.add_error('file', exc)
            error = _error_context(exc); status = _error_status(exc)
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='certificates',
        specialist=person, upload_form=form, documents=_document_cards(specialist_documents.documents_for_current_person(person), actor, True),
        **error), status=status)


@workspace
def specialist_workspace_review(request, pk):
    actor = request.specialist_actor
    claims_allowed = _claim_reviewer(actor)
    documents_allowed = specialist_documents.can_review_documents(actor)
    if not claims_allowed and not documents_allowed:
        raise Http404
    person = get_object_or_404(Specialist, pk=pk)
    error = {}; status = 200
    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            if action in ('claim_reject', 'document_reject') and not request.POST.get('reason', '').strip():
                raise ValidationError(_("Укажите причину отклонения."))
            if action in ('claim_approve', 'claim_reject') and claims_allowed:
                item = get_object_or_404(SpecialistClaim, pk=_posted_id(request, 'claim_id'), specialist=person)
                specialist_domain.review_claim(actor=actor, claim_id=item.pk,
                    expected_version=request.POST.get('expected_version'), approve=action == 'claim_approve',
                    reason=request.POST.get('reason', ''))
            elif action in ('document_approve', 'document_reject') and documents_allowed:
                with transaction.atomic():
                    specialist_domain.lock_actor(actor)
                    Specialist.objects.select_for_update().get(pk=person.pk)
                    doc = get_object_or_404(SpecialistDocument.objects.select_for_update(),
                        pk=_posted_id(request, 'document_id'), specialist=person)
                    _current_document(doc, request.POST.get('document_version'))
                    specialist_documents.review_document(actor=actor, document_id=doc.pk,
                        approve=action == 'document_approve', reason=request.POST.get('reason', ''))
            else:
                raise Http404
            return redirect('specialist_workspace_review', pk=person.pk)
        except ValidationError as exc:
            error = _error_context(exc); status = _error_status(exc)
    claims = list(person.person_claims.select_related('applicant').order_by('-pk')) if claims_allowed else []
    for claim in claims:
        claim.can_review = claim.status == SpecialistClaim.PENDING
        claim.status_label = _claim_status(claim.status)
    return render(request, 'pages/specialist_workspace.html', _context(request, mode='review',
        specialist=person, claims=claims,
        documents=_document_cards(person.documents.all(), actor) if documents_allowed else [],
        **error), status=status)


def _claim_status(status):
    return {SpecialistClaim.PENDING: _("Ожидает решения модератора"), SpecialistClaim.APPROVED: _("Подтверждено"),
            SpecialistClaim.REJECTED: _("Отклонено"), SpecialistClaim.WITHDRAWN: _("Запрос отозван")}.get(
                status, _("На проверке"))


@workspace
def specialist_workspace_proposal(request, draft_id=None):
    from uuid import uuid4,UUID
    from catalog.services.phone_numbers import safe_phone
    from catalog.services.specialist_proposal_drafts import get_proposal, proposal_forms, save_proposal, saved_profile_subject
    draft=None
    if draft_id is not None:
        draft=get_proposal(actor=request.specialist_actor,draft_id=draft_id)
        if draft.submitted_at:
            if draft.submitted_specialist_id:return redirect('specialist_workspace_index')
            raise Http404
        if draft.submitted_specialist_id and draft.submitted_specialist.status != Specialist.STATUS_DRAFT:
            messages.info(request, _('Статус анкеты изменился. Проверьте результат в личном кабинете.'))
            return redirect('specialist_workspace_index')
    key=draft.pk if draft else uuid4()
    status=200
    if request.method=='POST':
        try:
            key=UUID(request.POST.get('draft_key',''))
        except ValueError:raise Http404
        if draft_id and key!=draft_id:raise Http404
        try:
            draft=save_proposal(actor=request.specialist_actor,draft_id=key,
                expected_version=request.POST.get('draft_version',''),data=request.POST,files=request.FILES,
                submit=request.POST.get('form_action')!='save_draft')
            request.session['specialist_saved_recovery']=[f'proposal-{key}','proposal-new']
            if draft.submitted_at:
                messages.success(request, _('Анкета отправлена на проверку.'))
                return redirect('specialist_workspace_index')
            messages.success(request, _('Черновик сохранён.'))
            return redirect('specialist_workspace_proposal_resume',draft_id=draft.pk)
        except ValidationError as exc:
            if draft is None:
                # Another tab may have saved this new form under the same draft key.
                draft = SpecialistProposalDraft.objects.filter(pk=key, actor=request.specialist_actor).first()
            form=getattr(exc,'form',None)
            locations=getattr(exc,'locations',None)
            if form is None:
                try:
                    form,locations=proposal_forms(actor=request.specialist_actor,data=request.POST,files=request.FILES,draft=draft)
                except ValidationError:
                    messages.info(request, _('Статус анкеты изменился. Проверьте результат в личном кабинете.'))
                    return redirect('specialist_workspace_index')
                form.is_valid();form.add_error(None,exc)
            status=_error_status(exc)
    else:
        form,locations=proposal_forms(actor=request.specialist_actor,payload=draft.payload if draft else None,draft=draft)
    if draft:
        profile_subject = saved_profile_subject(draft)
    elif request.method == 'POST':
        profile_subject = request.POST.get('profile_subject', 'other')
    else:
        profile_subject = 'self'
        account_name = request.specialist_actor.get_full_name().strip()
        if account_name and len(account_name) <= form.fields['name'].max_length:
            form.initial['name'] = account_name
    from catalog.services.specialist_proposal_documents import qualification_formset
    qualifications = getattr(form, 'qualification_formset', None)
    if qualifications is None:
        qualifications = qualification_formset(
            draft=draft, subject=profile_subject, data=request.POST if request.method == 'POST' else None,
            files=request.FILES if request.method == 'POST' else None)
    account_phone = ''
    if profile_subject == 'self' and not form['phone'].value():
        account_profile = getattr(request.specialist_actor, 'profile', None)
        account_phone = safe_phone(getattr(account_profile, 'phone', ''))
    lang=(get_language() or 'az').split('-')[0]
    return render(request,'pages/owner_specialist_create.html',_context(request,mode='profile',
        form=form,locations=locations,is_proposal=True,proposal_draft=draft,draft_key=key,
        profile_subject=profile_subject, account_phone_for_public_profile=account_phone,
        qualification_formset=qualifications,
        draft_version=request.POST.get('draft_version','0') if status==409 else draft.version if draft else '0',
        recovery_actor=request.specialist_actor.pk,recovery_entity=f'proposal-{key}' if draft else 'proposal-new',
        recovery_version=request.POST.get('draft_version','0') if status==409 else str(draft.version) if draft else '0',
        recovery_server_version=str(draft.version) if draft else '0',server_saved_at=draft.updated_at if draft else None,
        grouped_specializations=_build_grouped_specializations(form,lang=lang)),status=status)


@workspace
def specialist_workspace_reopen(request, pk):
    """Let the author of a rejected profile fix it and send it to moderation again."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    from catalog.services import specialist_moderation
    try:
        draft = specialist_moderation.reopen_rejected(actor=request.specialist_actor, specialist_id=pk)
    except ValidationError:
        messages.info(request, _('Статус анкеты изменился. Проверьте результат в личном кабинете.'))
        return redirect('specialist_workspace_index')
    messages.info(request, _('Исправьте анкету по комментарию модератора и отправьте её снова.'))
    return redirect('specialist_workspace_proposal_resume', draft_id=draft.pk)


@workspace
def specialist_proposal_photo(request,draft_id):
    from catalog.services.specialist_proposal_drafts import get_proposal
    if request.method!='GET':return HttpResponseNotAllowed(['GET'])
    draft=get_proposal(actor=request.specialist_actor,draft_id=draft_id)
    if not draft.photo or draft.submitted_at:raise Http404
    response=FileResponse(draft.photo.open('rb'),content_type=draft.photo_content_type or 'image/jpeg')
    response['Cache-Control']='private, no-store'
    response['X-Content-Type-Options']='nosniff'
    response['Content-Security-Policy']="default-src 'none'; sandbox"
    return response


@never_cache
@require_safe
def specialist_proposal_document(request, draft_id, document_id, page=None):
    from catalog.controllers.specialist_document_preview import document_image_response, document_reader_response
    from catalog.models import SpecialistProposalDocument
    from catalog.services import features
    if not request.user.is_authenticated or not features.is_specialists_section_enabled():
        return HttpResponseNotFound()
    document = SpecialistProposalDocument.objects.filter(
        pk=document_id, draft_id=draft_id, draft__actor_id=request.user.pk, draft__actor__is_active=True,
        draft__submitted_at__isnull=True, file__startswith='specialist-documents/',
        document_type__in=['diploma', 'certificate'],
    ).first()
    if document is None:
        return HttpResponseNotFound()
    if page is not None:
        return document_image_response(request, document, page)
    return document_reader_response(request, document, page_route='specialist_proposal_document_page',
                                    route_args=[draft_id, document_id])
