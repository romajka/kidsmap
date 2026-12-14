"""Shared public aggregates, versioned on committed catalog writes."""
import hashlib
import json
import logging
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from time import time_ns

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

logger = logging.getLogger(__name__)
VERSION_KEY = 'km:public-data:version'
TIMEOUT = 600  # Also bounds staleness for time-based tariff and publication rules.
IGNORED_MODEL_MARKERS = ('analytics', 'ingress', 'tracking', 'conversion', 'draft',
                         'session', 'outbox', 'sitevisit', 'funnelevent')
# git archive expands this file when the release image is assembled.
ARCHIVE_REVISION = Path(__file__).with_name("deploy_revision.txt").read_text().strip()
# Unversioned local builds can reuse aggregates within a process only.
PROCESS_SCOPE = f"local-{time_ns()}"


@lru_cache(maxsize=1)
def checkout_revision():
    if not (settings.BASE_DIR / ".git").exists():
        return ""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=settings.BASE_DIR, text=True,
            stderr=subprocess.DEVNULL, timeout=1,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def deployment_revision():
    revision = settings.PAGE_CACHE_DEPLOY_SHA or ARCHIVE_REVISION
    if revision.startswith("$Format:"):
        revision = checkout_revision()
    return revision if re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", revision) else ""


def data_version():
    # A freshly allocated generation also handles eviction of just the version key.
    try:
        return cache.get_or_set(VERSION_KEY, time_ns, timeout=None)
    except Exception:
        logger.warning('Public cache version unavailable', exc_info=True)
        return None


def bump_data_version():
    try:
        try:
            cache.incr(VERSION_KEY)
        except ValueError:  # Missing/evicted key, possibly with older entries still cached.
            cache.set(VERSION_KEY, time_ns(), timeout=None)
    except Exception:
        logger.warning('Public cache invalidation failed', exc_info=True)


def invalidate_on_commit(using):
    transaction.on_commit(bump_data_version, using=using)


def affects_public_data(model):
    meta = model._meta.concrete_model._meta
    if meta.app_label != 'catalog':
        return False
    name = f"{meta.model_name} {meta.model.__module__.rsplit('.', 1)[-1]}".lower()
    return not any(marker in name for marker in IGNORED_MODEL_MARKERS)


def cached(name, parts, build, timeout=TIMEOUT):
    """Cache only public values. A transaction must read its own pending writes."""
    if not transaction.get_connection().get_autocommit():
        return build()
    version = data_version()
    if version is None:
        return build()
    # The same published records can match different filters after a deployment.
    scope = deployment_revision() or PROCESS_SCOPE
    encoded = json.dumps(parts, sort_keys=True, default=str).encode()
    digest = hashlib.sha256(encoded).hexdigest()[:24]
    key = f'km:public:{scope}:{version}:{name}:{digest}'
    try:
        hit = cache.get(key)
    except Exception:
        return build()
    if hit is not None:
        return hit
    value = build()
    try:
        cache.set(key, value, timeout)
    except Exception:
        logger.warning('Could not store public aggregate %s', name, exc_info=True)
    return value
