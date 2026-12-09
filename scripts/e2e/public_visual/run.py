"""Run public visual snapshots with a disposable Django server and pinned Chromium."""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from compare import exceeds_tolerance, pixel_difference
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
EXPECTED = HERE / 'snapshots'
# Exact Linux AMD64 image used to capture and review the reference pixels.
PLAYWRIGHT_IMAGE = (
    'mcr.microsoft.com/playwright:v1.62.1-noble'
    '@sha256:c091b21d9fae78c76e85cd4356431e9b018402f172a214fc7d7a5e9a7e29d8ac'
)
sys.path.insert(0, str(ROOT / 'scripts'))


def wait_for_server(origin, server):
    opener = build_opener(ProxyHandler({}))
    for _ in range(840):
        if server.poll() is not None:
            raise RuntimeError('The disposable Django server exited. See server.log.')
        try:
            with opener.open(origin + '/healthz', timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.25)
    raise RuntimeError('The disposable Django server did not become ready. See server.log.')


def capture(output, mode, measure_lighthouse):
    from dev_checks import disposable_django

    module = ROOT / '.tmp/place-e2e-runtime/node_modules/playwright'
    if not module.is_dir():
        raise RuntimeError('Install Playwright 1.62.1 under .tmp/place-e2e-runtime (see README).')
    if not (ROOT / 'node_modules/@axe-core/playwright').is_dir():
        raise RuntimeError('Run npm ci to install the browser accessibility checker.')
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    with (
        disposable_django() as (_, env),
        TemporaryDirectory(prefix='public-visual-fixture-', dir=ROOT / '.tmp') as fixture_dir,
        (output / 'server.log').open('w') as log,
    ):
        manifest = Path(fixture_dir) / 'visual-fixture.json'
        command = [sys.executable, '-u', str(HERE / 'serve.py'), str(port), str(manifest)]
        if mode == 'home-first-screen':
            command.append('--hero-gallery')
        if mode == 'css-coverage':
            command.append('--catalog-map-coverage')
        if mode == 'home-map-events':
            command.append('--home-map-events')
        with subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT) as server:
            try:
                wait_for_server(origin, server)
                container = [
                    'docker', 'run', '--rm', '--platform', 'linux/amd64', '--network', 'host',
                    '--user', f'{os.getuid()}:{os.getgid()}', '--env', 'HOME=/tmp',
                    '--env', f'KIDSMAP_PLAYWRIGHT_MODULE={module}', '--workdir', str(ROOT),
                    '--mount', f'type=bind,src={ROOT},dst={ROOT},readonly',
                    '--mount', f'type=bind,src={manifest},dst=/tmp/visual-fixture.json,readonly',
                    '--mount', f'type=bind,src={output},dst={output}',
                    PLAYWRIGHT_IMAGE, 'node',
                ]
                fixture_args = ['/tmp/visual-fixture.json', origin]
                if mode != 'lighthouse-only':
                    subprocess.run([
                        *container, str(HERE / 'capture.cjs'), *fixture_args, str(output / 'actual'), mode,
                    ], check=True)
                if mode in ('all', 'lighthouse-only'):
                    # Capture the original-photo fallback before preparing responsive media for Lighthouse.
                    subprocess.run([*command, '--prepare-home-gallery'], cwd=ROOT, env=env, check=True)
                    args = ['--measure'] if measure_lighthouse else []
                    subprocess.run([
                        *container, str(HERE / 'lighthouse.cjs'), *fixture_args, str(output), *args,
                    ], check=True)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def compare(output, update):
    current = {p.name for p in (output / 'actual').glob('*.png')}
    expected = {p.name for p in EXPECTED.glob('*.png')}
    if not current:
        raise RuntimeError('No visual snapshots were captured.')
    failed = (expected - current) | (set() if update else current - expected)
    for name in sorted(failed):
        print(f'{name}: unexpected or missing reference')
    if update:
        if failed:
            return False
        EXPECTED.mkdir(parents=True, exist_ok=True)
        for name in current:
            shutil.copyfile(output / 'actual' / name, EXPECTED / name)
        print(f'Updated {len(current)} snapshots. Review each changed PNG before committing.')
        return True

    unchanged = 0
    for name in sorted(current & expected):
        with Image.open(EXPECTED / name) as baseline, Image.open(output / 'actual' / name) as rendered:
            changed, diff = pixel_difference(baseline, rendered)
            total = diff.width * diff.height
            unchanged += changed == 0
            print(f'{name}: {changed}/{total} changed pixels ({changed / total:.4%})')
            if baseline.size != rendered.size or exceeds_tolerance(changed, total):
                failed.add(name)
                (output / 'diff').mkdir(exist_ok=True)
                diff.save(output / 'diff' / name)
    print(f'{unchanged}/{len(current)} without counted differences. {len(failed)} failed.')
    return not failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--update', action='store_true', help='Manually refresh reviewed reference PNGs.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--axe-only', action='store_true', help='Run the mobile accessibility checks.')
    mode.add_argument('--lighthouse-only', action='store_true', help='Run mobile Lighthouse without screenshots.')
    mode.add_argument('--css-coverage', action='store_true',
                      help='Record public styles not exercised by the browser fixtures.')
    mode.add_argument('--home-first-screen', action='store_true',
                      help='Check the homepage photo gallery and deferred map on all three locales.')
    mode.add_argument('--home-map-events', action='store_true',
                      help='Check opening and dismissing an event from the homepage map list.')
    parser.add_argument('--measure-lighthouse', action='store_true', help='Measure Lighthouse before setting limits.')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.update and os.getenv('CI'):
        parser.error('Snapshot updates are disabled in CI.')
    if args.update and (args.axe_only or args.lighthouse_only or args.css_coverage
                        or args.home_first_screen or args.home_map_events):
        parser.error('--update requires screenshot captures.')
    if args.measure_lighthouse and (not args.lighthouse_only or os.getenv('CI')):
        parser.error('--measure-lighthouse requires a local --lighthouse-only run.')
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True)
    else:
        (ROOT / '.tmp').mkdir(exist_ok=True)
        output = Path(mkdtemp(prefix='public-visual-', dir=ROOT / '.tmp'))
    print(f'Visual evidence: {output}', flush=True)
    selected_mode = (
        'axe-only' if args.axe_only else 'lighthouse-only' if args.lighthouse_only
        else 'css-coverage' if args.css_coverage
        else 'home-first-screen' if args.home_first_screen
        else 'home-map-events' if args.home_map_events else 'all'
    )
    capture(output, selected_mode, args.measure_lighthouse)
    if selected_mode != 'all':
        return 0
    return 0 if compare(output, args.update) else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
