"""Stage and review changes without writing to the published specialist row."""
from copy import copy

from django import forms
from django.utils.datastructures import MultiValueDict
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F
from django.db.models.fields.files import FieldFile
from django.http import FileResponse, Http404
from django.utils import timezone
from django.utils.translation import gettext as _

from catalog.forms import OwnerSpecialistForm
from catalog.forms_specialist_locations import practice_location_formset
from catalog.forms_specialist_pricing import submitted_package_rows
from catalog.models import Specialist, SpecialistProfileRevision
from catalog.services import specialist_domain, specialist_moderation
from catalog.services.owner_specialist_use_cases import _create_pending_documents, persist_profile_form
from catalog.services.specialist_proposal_drafts import MULTI_FIELDS, PUBLIC_FIELDS, _payload, _revision_payload, proposal_data


LEGACY_LOCATION_FIELDS = ('location_place', 'location_address', 'location_region', 'location_district', 'location_metro')


def is_live(person):
    return person.status == Specialist.STATUS_PUBLISHED and person.is_active


def current_revision(person, actor, *, lock=False):
    if not is_live(person):
        return None
    queryset = SpecialistProfileRevision.objects.filter(specialist=person, actor=actor)
    if lock:
        queryset = queryset.select_for_update()
    return queryset.first()


def pending_revisions():
    return SpecialistProfileRevision.objects.filter(
        submitted_at__isnull=False, actor__is_active=True,
        actor_id=F('specialist__verified_person_user_id'), specialist__person_verified_at__isnull=False,
        specialist__status=Specialist.STATUS_PUBLISHED, specialist__is_active=True,
    ).select_related('specialist', 'actor').order_by('submitted_at', 'pk')


def profile_version(person, revision):
    version = person.updated_at.isoformat()
    if revision:
        version += f'|{revision.pk}|{revision.version}'
    return version


def set_revision_photo(form, revision):
    if revision.photo:
        form.initial['photo'] = revision.photo
    elif revision.payload.get('photo-clear'):
        form.initial['photo'] = False


def profile_form(*, person, actor, revision=None, data=None, files=None, submit=False):
    initial = {}
    if revision and data is None:
        payload = revision.payload
        for name in PUBLIC_FIELDS | set(LEGACY_LOCATION_FIELDS):
            if name not in payload and name in {'price_from', 'price_to'}:
                continue
            values = payload.get(name, [])
            if name in MULTI_FIELDS:
                initial[name] = values
            else:
                initial[name] = values[-1] if values else ''
        for name in ('language_az', 'language_ru', 'language_en', 'visit_citywide'):
            initial[name] = forms.BooleanField(required=False).to_python(initial[name])
        initial['pricing_packages'] = submitted_package_rows(proposal_data(payload))
    form = OwnerSpecialistForm(data, files, instance=person, actor=actor, initial=initial,
                               draft_save_only=data is not None and not submit)
    if revision:
        set_revision_photo(form, revision)
    location_data = proposal_data(revision.payload) if data is None and revision else data
    if person and (data is None or 'locations-TOTAL_FORMS' in data):
        form.locations = practice_location_formset(
            actor=actor, specialist=form.instance,
            data=location_data if location_data is not None and 'locations-TOTAL_FORMS' in location_data else None,
            require_active=submit or (data is None and revision is None),
        )
    return form


def _create_revision(person, actor):
    # A draft from an earlier identity must stay private even after a new
    # identity is confirmed for the same profile.
    SpecialistProfileRevision.objects.filter(specialist=person).delete()
    return SpecialistProfileRevision(specialist=person, actor=actor, base_updated_at=person.updated_at)


def submit_missing_portrait(*, person, actor, photo):
    """The add-photo shortcut submits a portrait even on an incomplete legacy profile."""
    revision = _create_revision(person, actor)
    revision.payload = _revision_payload(person, 'self')
    revision.payload.pop('profile_subject', None)
    revision.portrait_only = True
    revision.version = 1
    revision.submitted_at = timezone.now()
    photo.seek(0)
    revision.photo.save(photo.name, photo, save=False)
    try:
        revision.save()
    except Exception:
        revision.photo.delete(save=False)
        raise


def save_revision(*, form, actor, person, revision, submit):
    """Called with the person locked and the owner form validated."""
    updated_live = revision and revision.base_updated_at != person.updated_at
    confirmed = form.data.get('confirm_live_changes') == 'on'
    if submit and updated_live and not confirmed:
        raise ValidationError(_('Опубликованная анкета изменилась. Проверьте поля и подтвердите отправку.'))

    if revision is None:
        revision = _create_revision(person, actor)
    if confirmed:
        revision.base_updated_at = person.updated_at

    previous_photo = revision.photo.name
    storage = revision.photo.storage
    new_photo = None
    try:
        photo = form.cleaned_data.get('photo')
        cleared = photo is False or (not photo and revision.payload.get('photo-clear'))
        if photo and not (isinstance(photo, FieldFile) and photo._committed):
            photo.seek(0)
            revision.photo.save(photo.name, photo, save=False)
            new_photo = revision.photo.name
        elif cleared:
            revision.photo = ''

        data = form.data
        if not hasattr(data, 'getlist'):
            data = MultiValueDict({name: value if isinstance(value, list) else [value] for name, value in data.items()})
        revision.payload = _payload(data)
        revision.payload.pop('profile_subject', None)
        revision.payload.update({name: data.getlist(name) for name in LEGACY_LOCATION_FIELDS if name in data})
        revision.payload['session_formats'] = list(form.cleaned_data.get('session_formats') or ())
        revision.payload['consultation_format'] = [form.instance.consultation_format]
        if cleared:
            revision.payload['photo-clear'] = ['on']
        else:
            revision.payload.pop('photo-clear', None)
        revision.submitted_at = timezone.now() if submit else None
        revision.portrait_only = False
        if submit:
            revision.moderation_note = ''
        revision.version += 1
        revision.save()
        _create_pending_documents(user=actor, specialist=person, form=form)
    except Exception:
        if new_photo:
            storage.delete(new_photo)
        raise
    if previous_photo and previous_photo != revision.photo.name:
        transaction.on_commit(lambda: storage.delete(previous_photo), robust=True)


def review_form(revision):
    return profile_form(person=copy(revision.specialist), actor=revision.actor, revision=revision,
                        data=proposal_data(revision.payload), submit=True)


def review_values(form, names):
    """Display candidate values in form order without hidden formset fields."""
    values = []
    for name, field in form.fields.items():
        if name not in names:
            continue
        value = form.cleaned_data.get(name)
        if isinstance(value, bool):
            value = _('Да') if value else ''
        elif isinstance(field, forms.ModelMultipleChoiceField) and value is not None:
            value = ', '.join(str(item) for item in value)
        elif isinstance(field, forms.MultipleChoiceField) and value:
            choices = dict(field.choices)
            value = ', '.join(str(choices.get(item, item)) for item in value)
        elif name == 'pricing_packages' and value:
            periods = {'month': _('В месяц'), 'package': _('За пакет')}
            value = ' · '.join(f"{row['amount']} AZN / {row['sessions']} ({periods[row['period']]})" for row in value)
        elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
            value = dict(field.choices).get(value, value)
        if value not in (None, '', []):
            values.append((field.label or name, value))
        elif name in form.changed_data:
            values.append((field.label or name, '—'))
    return values


def portrait_response(revision):
    if not revision or not revision.photo:
        raise Http404
    try:
        stream = revision.photo.open('rb')
    except FileNotFoundError as exc:
        raise Http404 from exc
    response = FileResponse(stream, content_type='image/webp')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


def can_moderate(actor):
    from catalog.services.staff_roles import is_volunteer
    return actor.is_active and actor.is_staff and not is_volunteer(actor) and actor.has_perm('catalog.change_specialist')


def review_revision(*, actor, specialist_id, version, decision, reason):
    """Use the same lock order as profile edits and revalidate against live data."""
    new_portrait = None
    try:
        with transaction.atomic():
            actor = specialist_domain.lock_actor(actor)
            if not can_moderate(actor):
                raise PermissionDenied
            person = Specialist.objects.select_for_update().get(pk=specialist_id)
            revision = current_revision(person, person.verified_person_user, lock=True)
            if not revision or not revision.submitted_at or version != profile_version(person, revision):
                raise ValidationError(_('Запись изменилась. Обновите страницу.'), code='stale_version')
            specialist_domain.require_person(revision.actor, person)
            if decision == 'approve':
                if revision.base_updated_at != person.updated_at:
                    raise ValidationError(_('Опубликованная версия изменилась. Верните правки автору.'), code='stale_version')
                old_portrait = person.photo.name
                form = None if revision.portrait_only else review_form(revision)
                if form is not None and not form.is_valid():
                    raise ValidationError(_('Проверьте поля формы.'))
                candidate = person if form is None else form.save(commit=False)
                if revision.photo:
                    try:
                        with revision.photo.open('rb') as stream:
                            candidate.photo = ContentFile(stream.read(), name='portrait.webp')
                    except FileNotFoundError as exc:
                        raise ValidationError(_('Фотография недоступна. Верните правки автору.')) from exc
                    new_portrait = candidate.photo
                if form is None:
                    if not new_portrait:
                        raise ValidationError(_('Фотография недоступна. Верните правки автору.'))
                    candidate.save(update_fields=['photo', 'updated_at'])
                else:
                    persist_profile_form(form, candidate, form.locations)
                revision.delete()
                specialist_moderation.notify_decision(candidate, specialist_moderation.APPROVED,
                                                      actor=actor, recipient=revision.actor)
            elif decision in {'return', 'reject'}:
                reason = reason.strip()[:specialist_moderation.REASON_LIMIT]
                if not reason:
                    raise ValidationError(_('Укажите причину решения.'))
                revision.submitted_at = None
                revision.moderation_note = reason
                revision.version += 1
                revision.save(update_fields=['submitted_at', 'moderation_note', 'version', 'updated_at'])
                result = specialist_moderation.NEEDS_CHANGES if decision == 'return' else specialist_moderation.REJECTED
                specialist_moderation.notify_decision(person, result, reason, actor=actor, recipient=revision.actor)
            else:
                raise ValidationError(_('Неизвестное действие.'))
    except Exception:
        if new_portrait and new_portrait._committed and new_portrait.name != old_portrait:
            new_portrait.storage.delete(new_portrait.name)
        raise
