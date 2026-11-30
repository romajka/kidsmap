"""Gate new Python and JavaScript findings and warn about new public CSS findings."""
import argparse
import json
import os
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    line: int
    column: int
    blocking: bool

    @property
    def identity(self):
        return self.code, self.message, self.blocking


def introduced(old, current):
    remaining = Counter(item.identity for item in old)
    for item in current:
        if remaining[item.identity]:
            remaining[item.identity] -= 1
        else:
            yield item


def protected_filename(path):
    name = Path(path).name
    return (
        (name == '.env' or name.startswith(('.env.', '.env-'))) and name != '.env.example'
        or name.endswith('.sqlite3')
        or name.startswith('kidsmap-') and name.endswith('.json')
    )


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def path_list(data):
    return {os.fsdecode(item) for item in data.split(b'\0') if item}


def changed_files(base, staged):
    mode = ['--cached'] if staged else []
    paths = path_list(git('diff', *mode, '--diff-filter=ACMRTUXB', '--no-renames', '--name-only', '-z', base, '--'))
    if not staged:
        paths.update(path_list(git('ls-files', '--others', '--exclude-standard', '-z')))
    return sorted(paths)


def base_blob(base, name):
    result = subprocess.run(['git', 'show', f'{base}:{name}'], cwd=ROOT, capture_output=True)
    return result.stdout if result.returncode == 0 else None


def check_json(command, source):
    result = subprocess.run(command, cwd=ROOT, input=source, capture_output=True)
    if result.returncode not in (0, 1):
        raise RuntimeError(result.stderr.decode(errors='replace').strip() or f'Lint failed: {command[0]}')
    return json.loads(result.stdout or b'[]')


def python_diagnostics(name, source):
    ruff = shutil.which('ruff')
    if not ruff:
        raise RuntimeError('Install the Python lint dependencies: pip install -r requirements-lint.txt')
    result = check_json([ruff, 'check', '--output-format=json', '--stdin-filename', name, '-'], source)
    for item in result:
        code = item['code'] or 'syntax'
        yield Diagnostic(
            code, item['message'], item['location']['row'], item['location']['column'],
            code.startswith(('F', 'B')) or code in {'syntax', 'invalid-syntax'},
        )


def js_diagnostics(name, source):
    eslint = ROOT / 'node_modules/eslint/bin/eslint.js'
    if not eslint.is_file():
        raise RuntimeError('Install the JavaScript lint dependencies: npm ci')
    result = check_json(['node', str(eslint), '--stdin', '--stdin-filename', name, '--format', 'json'], source)
    for file in result:
        for item in file['messages']:
            yield Diagnostic(item['ruleId'] or 'syntax', item['message'], item.get('line', 1),
                             item.get('column', 1), item['severity'] == 2)


def css_diagnostics(name, source):
    script = ROOT / 'scripts/lint_css.cjs'
    for item in check_json(['node', str(script), name], source):
        yield Diagnostic(item['code'], item['message'], item['line'], item['column'], False)


def lint_paths(paths, base, staged, python_only):
    blocking = 0
    checked = 0
    for name in paths:
        file = ROOT / name
        if file.is_symlink():
            continue
        if name.endswith('.py'):
            analyze = python_diagnostics
        elif not python_only and name.startswith('static/js/') and name.endswith('.js'):
            analyze = js_diagnostics
        elif not python_only and name.startswith('static/css/') and name.endswith('.css'):
            analyze = css_diagnostics
        else:
            continue
        source = git('show', f':{name}') if staged else file.read_bytes()
        old = base_blob(base, name)
        baseline = analyze(name, old) if old is not None else ()
        for item in introduced(baseline, analyze(name, source)):
            severity = 'error' if item.blocking else 'warning'
            print(f'{name}:{item.line}:{item.column}: {severity} {item.code} {item.message}')
            blocking += item.blocking
        checked += 1
    print(f'Checked {checked} changed files. Blocking new findings: {blocking}.')
    return bool(blocking)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default=os.getenv('KIDSMAP_LINT_BASE'))
    parser.add_argument('--staged', action='store_true')
    parser.add_argument('--python-only', action='store_true')
    parser.add_argument('--check-files-only', action='store_true')
    args = parser.parse_args()
    try:
        reference = args.base or ('HEAD' if args.staged else 'origin/main')
        base = git('merge-base', 'HEAD', reference).decode().strip()
        paths = changed_files(base, args.staged)
        forbidden = [name for name in paths if protected_filename(name)]
        for name in forbidden:
            print(f'{name}: blocked environment, database or key filename')
        if args.check_files_only or forbidden:
            return bool(forbidden)
        return lint_paths(paths, base, args.staged, args.python_only)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
