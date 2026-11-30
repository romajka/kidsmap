"""Run local Django checks with disposable SQLite, media, cache and locales."""
import argparse
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from build_isolated_locales import build

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def disposable_django():
    scratch = ROOT / '.tmp'
    scratch.mkdir(exist_ok=True)
    # The locale compiler requires its owned output to be below checkout .tmp.
    with TemporaryDirectory(prefix='local-check-locales-', dir=scratch) as locales:
        with TemporaryDirectory(prefix='kidsmap-local-check-', dir='/tmp' if os.name == 'posix' else None) as root:
            manifest = build(ROOT / 'locale', Path(locales) / 'compiled', ['az', 'ru', 'en'], 'native')
            env = {
                'PATH': os.environ.get('PATH', os.defpath),
                'HOME': root, 'TMPDIR': root, 'LANG': 'C.UTF-8', 'TZ': 'Asia/Baku',
                'DJANGO_TESTING': '1', 'DJANGO_DEBUG': '1',
                'DJANGO_SETTINGS_MODULE': 'local_qa_settings',
                'KIDSMAP_LOCAL_QA_ROOT': root,
                'KIDSMAP_LOCAL_QA_LOCALES': manifest['locale_root'],
                'PYTHONDONTWRITEBYTECODE': '1',
                'PYTHONPATH': str(ROOT / 'scripts'),
            }
            yield Path(root), env


def manage(env, *args):
    return subprocess.run([sys.executable, 'manage.py', *args], cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['test-fast', 'test-module', 'check'])
    parser.add_argument('labels', nargs='*')
    args = parser.parse_args()
    if (args.command == 'test-module') != bool(args.labels):
        parser.error('test-module requires at least one test label')
    with disposable_django() as (_, env):
        if args.command == 'check':
            manage(env, 'check')
            manage(env, 'makemigrations', '--check', '--dry-run')
        elif args.command == 'test-fast':
            # Smoke uses the current models. test-module and the Postgres gate exercise migration history.
            env['KIDSMAP_QA_SMOKE'] = '1'
            labels = (ROOT / 'scripts/smoke_tests.txt').read_text(encoding='utf-8').splitlines()
            manage(env, 'test', *labels)
        else:
            manage(env, 'test', *args.labels)


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
