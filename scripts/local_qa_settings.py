"""Settings for the credential-free developer and visual test entry points."""
import os
from pathlib import Path

from config.settings import *  # noqa: F403
from config.settings import TESTING

if not TESTING:
    raise RuntimeError('This profile requires DJANGO_TESTING=1.')

_local_root = Path(os.environ['KIDSMAP_LOCAL_QA_ROOT'])
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': _local_root / 'qa.sqlite3',
        'TEST': {'MIGRATE': os.environ.get('KIDSMAP_QA_SMOKE') != '1'},
    },
}
LOCALE_PATHS = [Path(os.environ['KIDSMAP_LOCAL_QA_LOCALES'])]
STATIC_ROOT = _local_root / 'static'
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

if os.environ.get('KIDSMAP_QA_SMOKE') == '1':
    TEST_RUNNER = 'local_smoke_runner.LocalSmokeRunner'
