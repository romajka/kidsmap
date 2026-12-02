"""Actor-bound staged mailbox change, separate from registration/login OTPs."""
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from math import ceil

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import get_language, override, pgettext, pgettext_lazy

from catalog.models import PendingEmailChange, UserEmailVerification
from catalog.services.email_identity import normalize_email

EMAIL_CHANGE_MESSAGES = {
    "sent": pgettext_lazy(
        "Account email change result", "Код отправлен на новый email. До подтверждения действует прежний адрес.",
    ),
    "confirmed": pgettext_lazy("Account email change result", "Email изменён и подтверждён."),
    "cancelled": pgettext_lazy("Account email change result", "Смена email отменена."),
    "invalid": pgettext_lazy("Account email change result", "Введите действующий шестизначный код из письма."),
    "expired": pgettext_lazy("Account email change result", "Срок действия кода истёк. Запросите новый код."),
    "attempts": pgettext_lazy("Account email change result", "Попытки закончились. Запросите новый код."),
    "unavailable": pgettext_lazy(
        "Account email change result", "Запрос изменился или уже обработан. Начните смену email заново.",
    ),
    "duplicate": pgettext_lazy("Account email change result", "Этот email уже используется. Укажите другой адрес."),
    "email": pgettext_lazy("Account email change result", "Укажите корректный email."),
    "mail": pgettext_lazy(
        "Account email change result", "Не удалось отправить код. Адрес не изменён. Попробуйте позже.",
    ),
    "cooldown": pgettext_lazy("Account email change result", "Повторная отправка доступна через %(seconds)s сек."),
}


def _email_language():
    return (get_language() or "az").split("-")[0]


def copy(key, **values):
    language = _email_language()
    with override(language if language in ("az", "en", "ru") else "az"):
        return str(EMAIL_CHANGE_MESSAGES[key]) % values


class EmailChangeError(ValidationError):
    def __init__(self, key, **values):
        super().__init__(copy(key, **values), code=key)


@dataclass(frozen=True)
class EmailChangeResult:
    ok: bool
    key: str

    @property
    def message(self):
        return copy(self.key)


def _actor(user):
    if not getattr(user, 'is_authenticated', False) or not getattr(user, 'pk', None):
        raise PermissionDenied
    actor = get_user_model().objects.select_for_update().filter(pk=user.pk, is_active=True).first()
    if actor is None:
        raise PermissionDenied
    return actor


def _destination_available(actor, email):
    if (get_user_model().objects.filter(email__iexact=email).exclude(pk=actor.pk).exists()
            or EmailAddress.objects.filter(email__iexact=email).exclude(user=actor).exists()):
        raise EmailChangeError('duplicate')


def _cooldown(pending, now):
    if pending and pending.resend_available_at and pending.resend_available_at > now:
        raise EmailChangeError('cooldown', seconds=ceil((pending.resend_available_at - now).total_seconds()))


def _clear(pending):
    pending.code_hash = ''
    pending.expires_at = None
    pending.attempts_left = 0
    pending.source_email = ''
    pending.email = ''
    pending.save(update_fields=['code_hash', 'expires_at', 'attempts_left', 'source_email', 'email', 'updated_at'])


def _challenge_message(code):
    language = _email_language()
    with override(language if language in ("az", "en", "ru") else "az"):
        subject = pgettext("Account email change email", "KidsMap: подтверждение смены email")
        if language in ("az", "en", "ru"):
            body = pgettext(
                "Account email change email",
                "Код смены email: %(code)s\n"
                "Действует 10 минут. Если вы не запрашивали смену, проигнорируйте письмо.",
            )
        else:
            body = pgettext("Account email change email", "Код смены email: %(code)s\nДействует 10 минут.")
    return subject, body % {"code": code}


def _send_challenge(actor, email, pending, now):
    _cooldown(pending, now)
    _destination_available(actor, email)
    code = f'{secrets.randbelow(1_000_000):06d}'
    try:
        subject, body = _challenge_message(code)
        sent = send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
        if sent != 1:
            raise OSError('mail_not_sent')
    except Exception:
        # No raw address, OTP, SMTP credentials or transport errors in diagnostics.
        raise EmailChangeError('mail') from None
    if pending is None:
        pending = PendingEmailChange(user=actor)
    pending.source_email = normalize_email(actor.email)
    pending.email = email
    pending.token = uuid.uuid4()
    pending.code_hash = make_password(code)
    pending.expires_at = now + timedelta(minutes=10)
    pending.resend_available_at = now + timedelta(seconds=60)
    pending.attempts_left = 5
    pending.save()
    return pending


@transaction.atomic
def request_email_change(*, actor, email):
    actor = _actor(actor)
    email = normalize_email(email)
    try:
        validate_email(email)
        if len(email) > get_user_model()._meta.get_field('email').max_length:
            raise ValidationError('length')
    except ValidationError:
        raise EmailChangeError('email') from None
    if email == normalize_email(actor.email):
        return None
    pending = PendingEmailChange.objects.select_for_update().filter(user=actor).first()
    return _send_challenge(actor, email, pending, timezone.now())


def _matching_challenge(actor, token):
    pending = PendingEmailChange.objects.select_for_update().filter(user=actor).first()
    if pending is None or not secrets.compare_digest(str(pending.token), str(token or '')):
        return None
    return pending


@transaction.atomic
def resend_email_change(*, actor, token):
    actor = _actor(actor)
    pending = _matching_challenge(actor, token)
    if (pending is None or not pending.code_hash or pending.source_email != normalize_email(actor.email)):
        raise EmailChangeError('unavailable')
    return _send_challenge(actor, pending.email, pending, timezone.now())


@transaction.atomic
def cancel_email_change(*, actor, token):
    actor = _actor(actor)
    pending = _matching_challenge(actor, token)
    if pending is None or not pending.code_hash:
        return EmailChangeResult(False, 'unavailable')
    _clear(pending)
    return EmailChangeResult(True, 'cancelled')


@transaction.atomic
def confirm_email_change(*, actor, token, code):
    actor = _actor(actor)
    pending = _matching_challenge(actor, token)
    if pending is None or not pending.code_hash:
        return EmailChangeResult(False, 'unavailable')
    if pending.source_email != normalize_email(actor.email):
        _clear(pending)
        return EmailChangeResult(False, 'unavailable')
    if pending.expires_at is None or pending.expires_at <= timezone.now():
        return EmailChangeResult(False, 'expired')
    if pending.attempts_left <= 0:
        return EmailChangeResult(False, 'attempts')
    raw_code = str(code or '').strip()
    if not re.fullmatch(r'[0-9]{6}', raw_code) or not check_password(raw_code, pending.code_hash):
        pending.attempts_left -= 1
        pending.save(update_fields=['attempts_left', 'updated_at'])
        return EmailChangeResult(False, 'invalid')
    try:
        _destination_available(actor, pending.email)
        with transaction.atomic():
            # User-row lock serializes profile requests, confirmations and team
            # acceptance. The database's existing normalized unique index also
            # protects a concurrent signup/Google callback on another actor.
            actor.email = pending.email
            actor.save(update_fields=['email'])
            UserEmailVerification.objects.update_or_create(user=actor, defaults={
                'email': actor.email, 'is_verified': True, 'verified_at': timezone.now(),
                'code_hash': '', 'expires_at': None, 'resend_available_at': None, 'attempts_left': 0,
            })
            EmailAddress.objects.filter(user=actor).update(primary=False, verified=False)
            address = EmailAddress.objects.filter(user=actor, email__iexact=actor.email).first()
            if address is None:
                address = EmailAddress(user=actor)
            address.email, address.verified, address.primary = actor.email, True, True
            address.save()
    except (EmailChangeError, IntegrityError):
        _clear(pending)
        return EmailChangeResult(False, 'duplicate')
    _clear(pending)
    return EmailChangeResult(True, 'confirmed')


def pending_for(actor):
    return PendingEmailChange.objects.filter(user=actor).exclude(code_hash='').first()
