"""Preserve and restore operational files without replaying forecasts."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from prism_records.checkpoint import create_checkpoint, restore_checkpoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('create')
    create.add_argument('--root', action='append', required=True, help='LABEL=PRIVATE_DIRECTORY')
    create.add_argument('--out', type=Path, required=True)
    restore = commands.add_parser('restore')
    restore.add_argument('--archive', type=Path, required=True)
    restore.add_argument('--sha256', required=True)
    restore.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'create':
        roots = {}
        for value in args.root:
            label, path = value.split('=', 1)
            if label in roots:
                raise ValueError('duplicate artifact root label')
            roots[label] = path
        result = create_checkpoint(roots, args.out)
    else:
        result = restore_checkpoint(args.archive, args.out, expected_sha256=args.sha256)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
