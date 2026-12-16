from __future__ import annotations

import logging
from contextlib import contextmanager
from datetime import datetime

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Case, Exists, F, Q, QuerySet, Subquery, When
from django.utils import timezone

from catalog.interfaces.repositories import (
    IAccountRepository,
    IEmailVerificationRepository,
    IPlaceChangeAuditRepository,
    IPlaceReviewRepository,
    IOwnerTeamRepository,
    IOwnerPlaceRepository,
    IPlaceOwnershipRequestRepository,
    IPlaceRepository,
    ISettingsRepository,
    ISiteReviewRepository,
    IUserProfileRepository,
)
from catalog.models import (
    CatalogContentSettings,
    FunnelEvent,
    OwnerTeamInvitation,
    OwnerTeamMembership,
    Place,
    PlaceChangeAudit,
    PlaceLike,
    PlacePhoto,
    PlaceOwnershipRequest,
    PlaceReview,
    SiteReview,
    SiteGalleryImage,
    SiteSettings,
    UserEmailVerification,
    UserProfile,
)

from catalog.services.content_quality import (
    approved_review_queryset,
    public_place_queryset,
    public_review_queryset,
)
from catalog.services.features import is_events_section_enabled

logger = logging.getLogger(__name__)

User = get_user_model()


class DjangoPlaceRepository(IPlaceRepository):
    def active_queryset(self) -> QuerySet:
        return public_place_queryset(Place.objects.all()).select_related("owner", "category")

    def active_queryset_with_gallery(self) -> QuerySet:
        return public_place_queryset(Place.objects.all()).select_related("owner").prefetch_related("gallery", "events")

    @staticmethod
    def home_recommendation_order():
        return (
            Case(When(is_home_recommended=True, then=F("home_recommended_order"))),
            Case(When(is_home_recommended=True, then=F("updated_at"))).desc(),
            "-likes_count", "-updated_at", "-id",
        )

    def top_popular(self, limit: int, *, public_rows=None, candidate_ids=None):
        if public_rows is not None:
            # Keep the DB's ordering, then return the same validated row snapshots.
            permanent = [place for place in public_rows.values() if not place.is_temporary]
            recommended = [place.pk for place in permanent if place.is_home_recommended]
            ids = recommended or [place.pk for place in permanent]
            ordering = ("home_recommended_order", "-updated_at", "-likes_count", "-id") if recommended else ("-likes_count", "-updated_at", "-id")
            ranked = Place.objects.filter(pk__in=ids).order_by(*ordering).values_list("pk", flat=True)[:limit]
            return [public_rows[pk] for pk in ranked]
        ordering = self.home_recommendation_order()
        if candidate_ids is not None:
            # Never load the content of a venue unpublished since the map scan.
            ranked_ids = self.active_queryset().filter(
                is_temporary=False, pk__in=candidate_ids,
            ).order_by().values("pk")[:limit]
        else:
            active_places = self.active_queryset().filter(is_temporary=False)
            recommended_places = active_places.filter(is_home_recommended=True)
            ranked_ids = active_places.filter(
                Q(is_home_recommended=True) | ~Exists(recommended_places),
            ).order_by(*ordering).values("pk")[:limit]
        # Keep the visibility joins separate from the full card joins.
        return (
            Place.objects.filter(pk__in=Subquery(ranked_ids))
            .select_related("owner", "category")
            .order_by(*ordering)
        )

    def map_ready_queryset(self, queryset: QuerySet | None = None) -> QuerySet:
        base_queryset = queryset if queryset is not None else self.active_queryset()
        return (
            base_queryset
            .select_related("subcategory", "confirmed_location")
            .prefetch_related("schedule_days__intervals")
        )

    def upcoming_temporary(self, limit: int = 8) -> QuerySet:
        if not is_events_section_enabled():
            return self.active_queryset().none()
        now = timezone.now()
        return (
            self.active_queryset()
            .filter(is_temporary=True, temporary_start__isnull=False)
            .filter(Q(temporary_end__isnull=True) | Q(temporary_end__gte=now))
            .order_by("temporary_start", "-rating_avg", "-likes_count")[:limit]
        )

    def filtered_active_queryset(self, *, created_after: datetime | None = None) -> QuerySet:
        qs = self.active_queryset()
        if created_after is not None:
            qs = qs.filter(created_at__gte=created_after)
        return qs

    def claim_candidates_for_user(self, *, user, query: str = "", limit: int = 8) -> QuerySet:
        normalized_query = (query or "").strip()
        qs = self.active_queryset().exclude(owner=user)
        if normalized_query:
            qs = qs.filter(
                Q(name__icontains=normalized_query)
                | Q(name_ru__icontains=normalized_query)
                | Q(name_en__icontains=normalized_query)
                | Q(name_az__icontains=normalized_query)
                | Q(district__icontains=normalized_query)
                | Q(address__icontains=normalized_query)
            )

        pending_place_ids = PlaceOwnershipRequest.objects.filter(
            applicant=user,
            status=PlaceOwnershipRequest.STATUS_PENDING,
        ).values_list("place_id", flat=True)
        qs = qs.exclude(id__in=pending_place_ids)

        return qs.order_by("-updated_at", "-id")[:limit]


class DjangoSiteReviewRepository(ISiteReviewRepository):
    def approved_queryset(self) -> QuerySet:
        return approved_review_queryset(SiteReview.objects.all()).order_by("-created_at")


class DjangoSettingsRepository(ISettingsRepository):
    def get_catalog_settings(self) -> CatalogContentSettings:
        return CatalogContentSettings.get_solo()

    def get_site_settings(self) -> SiteSettings:
        return SiteSettings.get_solo()

    def list_site_gallery_images(self, *, placement: str) -> QuerySet:
        return SiteGalleryImage.objects.filter(
            placement=placement,
            is_active=True,
        ).order_by("order", "id")


class DjangoUserProfileRepository(IUserProfileRepository):
    def get_or_create_for_user(self, user) -> UserProfile:
        return UserProfile.get_or_create_for_user(user)

    def set_phone(self, *, user, phone: str) -> UserProfile:
        profile = self.get_or_create_for_user(user)
        normalized_phone = (phone or "").strip()
        if profile.phone != normalized_phone:
            profile.phone = normalized_phone
            profile.save(update_fields=["phone", "updated_at"])
        return profile

    def set_gender(self, *, user, gender: str) -> UserProfile:
        profile = self.get_or_create_for_user(user)
        normalized_gender = (gender or "").strip().upper()
        valid_gender_values = {value for value, _ in UserProfile.GENDER_CHOICES}
        if normalized_gender not in valid_gender_values:
            normalized_gender = UserProfile.GENDER_UNSPECIFIED
        if profile.gender != normalized_gender:
            profile.gender = normalized_gender
            profile.save(update_fields=["gender", "updated_at"])
        return profile

    def set_avatar(self, *, user, avatar=None, clear: bool = False) -> UserProfile:
        profile = self.get_or_create_for_user(user)
        if clear:
            if profile.avatar:
                try:
                    profile.avatar.delete(save=False)
                except Exception:
                    pass
                profile.avatar = ""
                profile.save(update_fields=["avatar", "updated_at"])
        elif avatar:
            if profile.avatar:
                try:
                    profile.avatar.delete(save=False)
                except Exception:
                    pass
            profile.avatar = avatar
            profile.save(update_fields=["avatar", "updated_at"])
        return profile



class DjangoEmailVerificationRepository(IEmailVerificationRepository):
    @contextmanager
    def locked_user(self, *, user_id):
        # The user exists before the first challenge. Locking only a challenge
        # cannot serialize concurrent first sends; all lifecycle paths lock the
        # user first, also matching Google/email-change lock ordering.
        with transaction.atomic():
            yield User.objects.select_for_update().filter(pk=user_id).first()

    def get_by_user(self, *, user) -> UserEmailVerification | None:
        return UserEmailVerification.objects.filter(user=user).first()

    def get_by_email(self, *, email: str) -> UserEmailVerification | None:
        normalized = (email or "").strip().lower()
        if not normalized:
            return None
        return (
            UserEmailVerification.objects.select_related("user")
            .filter(email__iexact=normalized)
            .first()
        )

    def get_pending_user_by_email(self, *, email: str):
        normalized = (email or "").strip().lower()
        if not normalized:
            return None
        return User.objects.filter(email__iexact=normalized, is_active=False).first()

    def save_challenge(
        self,
        *,
        user,
        email: str,
        code_hash: str,
        expires_at,
        resend_available_at,
        attempts_left: int,
    ) -> UserEmailVerification:
        normalized = (email or "").strip().lower()
        verification, _ = UserEmailVerification.objects.update_or_create(
            user=user,
            defaults={
                "email": normalized,
                "code_hash": code_hash,
                "expires_at": expires_at,
                "resend_available_at": resend_available_at,
                "attempts_left": attempts_left,
                "is_verified": False,
                "verified_at": None,
            },
        )
        return verification

    def mark_verified(self, *, verification: UserEmailVerification, verified_at) -> UserEmailVerification:
        verification.is_verified = True
        verification.verified_at = verified_at
        verification.code_hash = ""
        verification.expires_at = None
        verification.resend_available_at = None
        verification.save(
            update_fields=[
                "is_verified",
                "verified_at",
                "code_hash",
                "expires_at",
                "resend_available_at",
                "updated_at",
            ]
        )
        return verification

    def decrement_attempts(self, *, verification: UserEmailVerification) -> UserEmailVerification:
        verification.attempts_left = max(int(verification.attempts_left or 0) - 1, 0)
        verification.save(update_fields=["attempts_left", "updated_at"])
        return verification


class DjangoAccountRepository(IAccountRepository):
    def list_user_favorite_likes(self, *, user) -> QuerySet:
        return (
            PlaceLike.objects.filter(user=user)
            .select_related("place", "place__owner")
            .order_by("-created_at")
        )

    def list_recent_place_open_events(self, *, user, limit: int = 50) -> QuerySet:
        safe_limit = max(int(limit or 1), 1)
        return (
            FunnelEvent.objects.filter(
                user=user,
                event_type__in=(FunnelEvent.EVENT_PLACE_OPEN, FunnelEvent.EVENT_PLACE_VIEW),
                place__isnull=False,
                place__is_active=True,
            )
            .select_related("place")
            .order_by("-created_at")[:safe_limit]
        )


class DjangoPlaceOwnershipRequestRepository(IPlaceOwnershipRequestRepository):
    def list_for_user(self, *, user) -> QuerySet:
        return (
            PlaceOwnershipRequest.objects.filter(applicant=user)
            .select_related("place", "moderated_by")
            .order_by("-created_at")
        )

    def latest_for_user_and_place(self, *, user, place: Place) -> PlaceOwnershipRequest | None:
        return (
            PlaceOwnershipRequest.objects.filter(applicant=user, place=place)
            .order_by("-created_at")
            .first()
        )

    def create_pending(self, *, place: Place, applicant, note: str, request_kind: str = "CLAIM") -> PlaceOwnershipRequest:
        return PlaceOwnershipRequest.objects.create(
            place=place,
            applicant=applicant,
            note=note or "",
            request_kind=request_kind,
            status=PlaceOwnershipRequest.STATUS_PENDING,
        )


class DjangoOwnerPlaceRepository(IOwnerPlaceRepository):
    def managed_queryset(self, *, user) -> QuerySet:
        from catalog.services.business_team import accessible_place_ids
        return Place.objects.filter(pk__in=accessible_place_ids(user=user)).order_by("-updated_at")

    def get_managed_by_pk(self, *, user, pk: int) -> Place | None:
        return self.managed_queryset(user=user).filter(pk=pk).first()

    def add_gallery_images(self, *, place: Place, image_files: list) -> None:
        saved_photos = []
        next_order = (
            place.gallery.order_by("-order").values_list("order", flat=True).first() or 0
        ) + 1
        try:
            for index, image in enumerate(image_files, start=next_order):
                if not image:
                    continue
                photo = PlacePhoto(place=place, image=image, order=index)
                try:
                    photo.save()
                except Exception:
                    logger.exception(
                        "Gallery image persistence failed: place_id=%s name=%s size=%s mime=%s",
                        place.pk,
                        getattr(image, "name", ""),
                        getattr(image, "size", 0),
                        getattr(image, "content_type", ""),
                    )
                    if photo.image.name:
                        try:
                            photo.image.storage.delete(photo.image.name)
                        except Exception:
                            pass
                    raise
                saved_photos.append(photo)
                if not photo.image.name or not photo.image.storage.exists(photo.image.name):
                    raise OSError(f"Gallery image was not persisted: {getattr(image, 'name', '')}")
        except Exception as exc:
            for photo in saved_photos:
                if photo.image.name:
                    try:
                        photo.image.storage.delete(photo.image.name)
                    except Exception:
                        pass
            raise OSError(f"Gallery image persistence failed: {exc}") from exc


class DjangoOwnerTeamRepository(IOwnerTeamRepository):
    def list_members(self, *, place_ids: list[int]) -> QuerySet:
        return (
            OwnerTeamMembership.objects.filter(place_id__in=place_ids, is_active=True)
            .select_related("place", "member", "invited_by")
            .order_by("place_id", "member__username", "member__email")
        )

    def list_invitations(self, *, place_ids: list[int]) -> QuerySet:
        return (
            OwnerTeamInvitation.objects.filter(place_id__in=place_ids)
            .select_related("place", "invited_by", "invited_user")
            .order_by("place_id", "-created_at")
        )

    def list_pending_invitations_for_user(self, *, user) -> QuerySet:
        from catalog.services.email_identity import current_email_for_privileges
        email = current_email_for_privileges(user)
        if not email:
            return OwnerTeamInvitation.objects.none()
        return (
            OwnerTeamInvitation.objects.filter(email=email, status=OwnerTeamInvitation.STATUS_PENDING)
            .select_related("place", "owner", "invited_by")
            .order_by("-created_at")
        )

    def create_invitation(self, *, place: Place, invited_by, email: str, role: str):
        from catalog.services.business_team import invite
        return invite(actor=invited_by, target_type="place", target_id=place.pk, email=email, role=role)


    def get_pending_owner_invitation(self, *, invitation_id: int) -> OwnerTeamInvitation | None:
        return (
            OwnerTeamInvitation.objects.filter(
                id=invitation_id,
                status=OwnerTeamInvitation.STATUS_PENDING,
            )
            .select_related("place", "owner", "invited_by")
            .first()
        )

    def get_pending_invitation_for_user(self, *, user, invitation_id: int) -> OwnerTeamInvitation | None:
        from catalog.services.email_identity import current_email_for_privileges
        email = current_email_for_privileges(user)
        if not email:
            return None
        return (
            OwnerTeamInvitation.objects.filter(
                id=invitation_id,
                email=email,
                status=OwnerTeamInvitation.STATUS_PENDING,
            )
            .select_related("place", "owner", "invited_by")
            .first()
        )

    def accept_invitation(self, *, invitation, user):
        from catalog.services.business_team import accept
        return accept(actor=user, target_type="place", invitation_id=invitation.pk, expected_target_id=invitation.place_id)


    def reject_invitation(self, *, invitation, actor=None):
        from catalog.services.business_team import decide_invitation
        return decide_invitation(actor=actor, target_type="place", invitation_id=invitation.pk)


    def cancel_invitation(self, *, invitation, actor=None):
        from catalog.services.business_team import decide_invitation
        return decide_invitation(actor=actor, target_type="place", invitation_id=invitation.pk, cancel=True)


    def update_membership_role(self, *, membership_id, role, actor=None, expected_version=None):
        from catalog.services.business_team import change_grant
        return change_grant(actor=actor, target_type="place", grant_id=membership_id, role=role, expected_version=expected_version)


    def remove_membership(self, *, membership_id, actor=None, expected_version=None):
        from catalog.services.business_team import change_grant
        change_grant(actor=actor, target_type="place", grant_id=membership_id, active=False, expected_version=expected_version)
        return True


    def list_active_memberships_for_user(self, *, user) -> QuerySet:
        return (
            OwnerTeamMembership.objects.filter(member=user, is_active=True)
            .select_related("place", "owner", "invited_by")
            .order_by("place_id")
        )


class DjangoPlaceReviewRepository(IPlaceReviewRepository):
    def list_for_place_scope(self, *, place_ids: list[int], include_unapproved: bool = True) -> QuerySet:
        qs = PlaceReview.objects.filter(place_id__in=place_ids).select_related("place", "user")
        if not include_unapproved:
            qs = public_review_queryset(qs)
        return qs.order_by("-created_at")

    def get_for_place_scope(self, *, review_id: int, place_ids: list[int]) -> PlaceReview | None:
        return (
            PlaceReview.objects.filter(id=review_id, place_id__in=place_ids)
            .select_related("place", "user")
            .first()
        )


class DjangoPlaceChangeAuditRepository(IPlaceChangeAuditRepository):
    def create_entries(self, *, place: Place, changed_by, source: str, changes: dict[str, tuple[object, object]]) -> list[PlaceChangeAudit]:
        entries: list[PlaceChangeAudit] = []
        for field_name, (old_value, new_value) in changes.items():
            if old_value == new_value:
                continue
            entries.append(
                PlaceChangeAudit(
                    place=place,
                    changed_by=changed_by,
                    source=source,
                    field_name=field_name,
                    old_value=self._stringify(old_value),
                    new_value=self._stringify(new_value),
                )
            )
        if entries:
            PlaceChangeAudit.objects.bulk_create(entries)
        return entries

    def _stringify(self, value: object) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "1" if value else "0"
        return str(value)
