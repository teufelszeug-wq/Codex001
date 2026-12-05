"""Prepare a pinned PRISM source tree without touching operational data."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPO = 'https://github.com/teufelszeug-wq/Codex001.git'
BRANCH = 'prism/independent-forecasts'


def git(*args, cwd=None):
    return subprocess.run(['git', *args], cwd=cwd, check=True, text=True,
                          capture_output=True, timeout=120,
                          env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}).stdout.strip()


def verify(tree, sha, url):
    if tree.is_symlink() or not tree.is_dir():
        raise ValueError('source directory missing or symlinked')
    if Path(git('rev-parse', '--show-toplevel', cwd=tree)).resolve() != tree.resolve():
        raise ValueError('not a standalone repository')
    if git('remote', 'get-url', 'origin', cwd=tree) != url:
        raise ValueError('origin mismatch')
    if git('rev-parse', 'HEAD', cwd=tree) != sha:
        raise ValueError('commit mismatch')
    if git('status', '--porcelain', '--untracked-files=all', cwd=tree):
        raise ValueError('working tree is dirty; preserve it')
    if not (tree / 'prism/scripts/run_race_day.py').is_file():
        raise ValueError('PRISM entrypoint missing')


def prepare(cache, sha, url=REPO, branch=BRANCH):
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('explicit full commit SHA required')
    cache = Path(cache).expanduser().resolve()
    tree = cache / sha
    if tree.exists() or tree.is_symlink():
        verify(tree, sha, url)
        return tree, 'REUSED'
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='prism-stage-', dir=cache) as stage:
        candidate = Path(stage) / 'source'
        git('clone', '--no-checkout', '--depth', '1', '--single-branch',
            '--branch', branch, '--', url, str(candidate))
        if git('rev-parse', 'HEAD', cwd=candidate) != sha:
            raise ValueError('branch advanced or pinned commit unavailable; refresh trusted SHA')
        git('checkout', '--detach', sha, cwd=candidate)
        verify(candidate, sha, url)
        candidate.rename(tree)
    return tree, 'CLONED'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--cache', type=Path,
                        default=Path(os.environ.get('PRISM_SOURCE_CACHE', Path.home() / '.cache/prism/source')))
    args = parser.parse_args()
    try:
        path, status = prepare(args.cache, args.commit)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'status': 'BLOCKED', 'error': str(error),
                          'detail': getattr(error, 'stderr', None), 'history_modified': False}))
        return 1
    print(json.dumps({'status': status, 'source': str(path), 'commit': args.commit,
                      'history_modified': False, 'operations_started': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
