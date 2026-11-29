from __future__ import annotations

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from catalog.forms import OwnerSpecialistForm
from catalog.models import Specialist, SpecialistDocument, SpecialistPracticeLocation
from catalog.services import specialist_domain


@dataclass(slots=True)
class OwnerSpecialistResult:
    ok: bool
    message: str
    form: OwnerSpecialistForm | None = None
    specialist: Specialist | None = None


def _sync_primary_location(*, specialist: Specialist, form: OwnerSpecialistForm) -> None:
    if not specialist.offers_office:
        specialist.practice_locations.filter(is_active=True).update(is_active=False)
        return

    values = {
        'place_id': getattr(form.cleaned_data.get('location_place'), 'pk', None),
        'address': form.cleaned_data.get('location_address') or '',
        'region_id': getattr(form.cleaned_data.get('location_region'), 'pk', None),
        'district_id': getattr(form.cleaned_data.get('location_district'), 'pk', None),
        'metro_id': getattr(form.cleaned_data.get('location_metro'), 'pk', None),
    }
    location = specialist.practice_locations.select_for_update().filter(is_primary=True).first()
    if location is not None and any(getattr(location, key) != value for key, value in values.items()):
        location.is_primary = False
        location.is_active = False
        location.save(update_fields=['is_primary', 'is_active'])
        location = None
    if location is None:
        location = SpecialistPracticeLocation(specialist=specialist, is_primary=True, **values)
    location.is_active = True
    location.save()


def _create_pending_documents(*, user, specialist: Specialist, form: OwnerSpecialistForm) -> None:
    from catalog.services.specialist_documents import upload_document
    for uploaded_file in form.cleaned_data.get("documents") or []:
        upload_document(
            actor=user, specialist_id=specialist.pk,
            document_type=SpecialistDocument.TYPE_CERTIFICATE,
            name=getattr(uploaded_file, "name", "") or _("Документ"),
            uploaded_file=uploaded_file,
        )


def persist_profile_form(form, specialist, locations):
    specialist.save()
    form.save_m2m()
    if locations is None:
        _sync_primary_location(specialist=specialist, form=form)
        return
    locations.instance = specialist
    locations.full_clean()
    if not locations.is_valid():
        raise ValidationError(_('Проверьте места приёма.'))
    from catalog.forms_specialist_locations import save_practice_locations
    save_practice_locations(specialist=specialist, formset=locations)


def save_owner_specialist_profile(
    *,
    user,
    form: OwnerSpecialistForm,
    draft_save_only: bool,
    expected_updated_at: str | None = None,
    locations=None,
    proposal_draft=None,
) -> OwnerSpecialistResult:
    with transaction.atomic():
        user = specialist_domain.lock_actor(user)
        is_new = form.instance.pk is None
        live_revision = False
        revision = None
        if not is_new:
            locked = Specialist.objects.select_for_update().get(pk=form.instance.pk)
            if proposal_draft is not None:
                specialist_domain.require_proposal_revision(user, locked, proposal_draft)
            else:
                specialist_domain.require_person(user, locked)
                from catalog.services.specialist_profile_revisions import current_revision, is_live, profile_version
                live_revision = is_live(locked)
                if live_revision:
                    revision = current_revision(locked, user, lock=True)
            current_version = profile_version(locked, revision) if live_revision else locked.updated_at.isoformat()
            if expected_updated_at is not None and expected_updated_at != current_version:
                raise ValidationError(_("Запись изменилась. Обновите страницу."), code='stale_version')
            form.instance = locked
            if live_revision and revision:
                from catalog.services.specialist_profile_revisions import set_revision_photo
                set_revision_photo(form, revision)
        # The controller may have validated already; rebind to the locked row.
        if locations is not None:
            form.locations = locations
        form.full_clean()
        if not form.is_valid():
            return OwnerSpecialistResult(ok=False, message=_("Проверьте поля формы."), form=form)
        if is_new and form.cleaned_data.get('documents'):
            form.add_error('documents', _("Документы может загрузить только подтверждённый специалист."))
            return OwnerSpecialistResult(ok=False, message=_("Проверьте поля формы."), form=form)
        if live_revision:
            from catalog.services.specialist_profile_revisions import save_revision
            save_revision(form=form, actor=user, person=locked, revision=revision, submit=not draft_save_only)
            message = _("Черновик профиля сохранён.") if draft_save_only else _("Изменения отправлены на проверку.")
            return OwnerSpecialistResult(ok=True, message=message, form=form, specialist=locked)
        specialist = form.save(commit=False)
        if is_new:
            specialist.owner = None
            specialist.created_by = user
            specialist.verified_person_user = None
            specialist.person_verified_at = None
        specialist.status = Specialist.STATUS_DRAFT if draft_save_only else Specialist.STATUS_PENDING
        persist_profile_form(form, specialist, locations if locations is not None else form.locations)
        _create_pending_documents(user=user, specialist=specialist, form=form)

    message = (
        _("Черновик профиля сохранён.")
        if draft_save_only
        else _("Профиль отправлен на модерацию. После проверки он появится в каталоге.")
    )
    return OwnerSpecialistResult(ok=True, message=message, form=form, specialist=specialist)
