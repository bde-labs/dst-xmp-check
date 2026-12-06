import argparse
import json
import sys
from .linter import LIMIT, lint_bytes


def main() -> int:
    parser = argparse.ArgumentParser(description='Check synthetic XMP metadata offline.')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('files', nargs='+')
    args = parser.parse_args()
    results = []
    failed = False
    for name in args.files:
        try:
            if name == '-':
                data = sys.stdin.buffer.read(LIMIT + 1)
            else:
                with open(name, 'rb') as source:
                    data = source.read(LIMIT + 1)
            findings = lint_bytes(data, name)
            results.append({'file': name, 'findings': findings})
        except (OSError, ValueError) as exc:
            print(f'{name}: {exc}', file=sys.stderr)
            failed = True
    if failed:
        return 2
    all_findings = [finding for result in results for finding in result['findings']]
    if args.json:
        summary = {'files': len(results), **{key + 's': sum(f['severity'] == key for f in all_findings) for key in ('error', 'warning', 'info')}}
        print(json.dumps({'files': results, 'summary': summary}))
    else:
        for finding in all_findings:
            print(f"{finding['file']} {finding['check_id']} {finding['severity']}: {finding['message']}")
    return int(any(f['severity'] == 'error' for f in all_findings))


if __name__ == '__main__':
    sys.exit(main())
