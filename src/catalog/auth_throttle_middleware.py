"""Rate-limit resolved authentication endpoints after CSRF validation."""
import logging
from django.http import HttpResponse, JsonResponse
from django.utils.html import format_html
from django.utils.deprecation import MiddlewareMixin
from django.utils.translation import override, pgettext, pgettext_lazy

from catalog.services.auth_throttle import retry_after

logger = logging.getLogger(__name__)

_FAILURES = {
    'rate_limited': pgettext_lazy("Authentication attempt limit", "Слишком много попыток. Повторите позже."),
    'temporarily_unavailable': pgettext_lazy(
        "Authentication attempt limit",
        "Вход и восстановление пароля временно недоступны. Повторите через минуту.",
    ),
}


class AuthThrottleMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if request.method != 'POST' or match is None:
            return None
        if match.view_name == 'account_login' and request.POST.get('auth_navigation') == '1':
            # The public view renders an unbound form and ignores credentials
            # in this branch. Opening it must not spend the login budget.
            return None
        if match.view_name in {'account_login', 'admin:login', 'localized_admin:login'}:
            action = 'login'
        elif match.view_name == 'password_reset':
            action = 'reset'
        else:
            return None
        try:
            seconds = retry_after(request, action)
            if not seconds:
                return None
            status, code = 429, 'rate_limited'
        except Exception:
            # Fail closed; never render DB/cache-dependent base templates or
            # expose backend exceptions, submitted identities or passwords.
            seconds, status, code = 60, 503, 'temporarily_unavailable'
            logger.error('Authentication throttle unavailable', extra={'action': action})
        language = getattr(request, 'LANGUAGE_CODE', 'az').split('-')[0]
        language = language if language in ('az', 'ru', 'en') else 'az'
        with override(language):
            message = str(_FAILURES[code])
            wait_message = pgettext("Authentication attempt limit", "Повторите через {seconds} сек.").format(
                seconds=seconds
            )
            back_label = pgettext("Authentication attempt limit", "Вернуться")
        ajax = (request.headers.get('x-requested-with') == 'XMLHttpRequest'
                or request.POST.get('is_ajax') == '1'
                or 'application/json' in request.headers.get('accept', ''))
        if ajax:
            response = JsonResponse({'ok': False, 'error': code, 'message': f'{message} {wait_message}',
                                     'retry_after': seconds}, status=status)
        else:
            response = HttpResponse(format_html(
                '<!doctype html><html lang="{}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>{}</title><style>{}</style></head><body><main>'
                '<p class="brand">KidsMap</p><h1>{}</h1><p>{}</p>'
                '<p><a href="{}">{}</a></p></main></body></html>',
                language, message,
                'body{margin:0;background:#f5f8f4;color:#203328;font:1rem/1.6 system-ui,sans-serif}'
                'main{max-width:36rem;margin:10vh auto;padding:1.5rem}'
                'h1{font-size:clamp(1.5rem,5vw,2rem);line-height:1.25}'
                '.brand,a{color:#136f38}a{display:inline-block;padding:.5rem 0;font-weight:600}'
                'a:focus-visible{outline:3px solid #136f38;outline-offset:4px}',
                message, wait_message, request.path, back_label), status=status)
        response['Retry-After'] = str(seconds)
        response['Cache-Control'] = 'no-store, private'
        response['X-Robots-Tag'] = 'noindex, nofollow'
        return response
