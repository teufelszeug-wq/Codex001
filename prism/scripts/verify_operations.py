"""Run every Python test directory with pytest and the Node suites.

Report software executions only, never model predictions or live race success.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def collect_test_groups(root):
    """Keep directory logs without executing nested Python tests twice."""
    files = sorted({p for pattern in ('test_*.py', '*_test.py')
                    for p in root.rglob(pattern) if p.is_file()})
    parents = sorted({p.parent for p in files})
    return [(str(parent.relative_to(root)), [p for p in files if p.parent == parent])
            for parent in parents]


def read_pytest_report(path):
    """Read JUnit evidence, keeping pytest 9 subtests out of method counts."""
    counts = {'tests_run': 0, 'subtests_run': 0, 'failures': 0,
              'errors': 0, 'skipped_count': 0}
    try:
        root = ElementTree.parse(path).getroot()
        suites = [root] if root.tag == 'testsuite' else list(root.findall('testsuite'))
        if root.tag not in {'testsuite', 'testsuites'} or not suites:
            raise ValueError('JUnit report has no test suites')
        declared_tests = 0
        test_ids = set()
        for suite in suites:
            values = {name: int(suite.attrib[name])
                      for name in ('tests', 'failures', 'errors', 'skipped')}
            if any(value < 0 for value in values.values()):
                raise ValueError('JUnit counts must be nonnegative')
            declared_tests += values['tests']
            counts['failures'] += values['failures']
            counts['errors'] += values['errors']
            counts['skipped_count'] += values['skipped']
            test_ids.update((case.get('classname'), case.get('name'))
                            for case in suite.findall('testcase'))
        counts['tests_run'] = len(test_ids)
        # Native pytest subtests increment suite totals without adding testcase
        # elements. Older pytest reports just the enclosing unittest method.
        counts['subtests_run'] = max(0, declared_tests - len(test_ids))
        if declared_tests and not test_ids:
            raise ValueError('JUnit report has counts but no test cases')
        if declared_tests < len(test_ids):
            raise ValueError('JUnit total is smaller than its test case count')
    except (OSError, ElementTree.ParseError, KeyError, ValueError) as error:
        counts['report_error'] = str(error)
    return counts


def verification_passed(returncode, counts, require_tests=True):
    return (returncode == 0 and not counts.get('report_error')
            and (counts.get('tests_run', 0) > 0 or not require_tests)
            and all(counts.get(key, 0) == 0
                    for key in ('failures', 'errors', 'skipped_count', 'cancelled', 'todo')))


def read_node_report(log):
    values = dict(re.findall(r'^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$',
                             log, flags=re.MULTILINE))
    if set(values) != {'tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'}:
        return {'tests_run': 0, 'report_error': 'Node TAP summary is missing'}
    return {'tests_run': int(values['tests']), 'tests_passed': int(values['pass']),
            'failures': int(values['fail']), 'errors': 0,
            'skipped_count': int(values['skipped']),
            'cancelled': int(values['cancelled']), 'todo': int(values['todo'])}


def read_legacy_report(path):
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
        return {'tests_run': int(report['new_tests']) + len(report['legacy_direct_tests']),
                'failures': int(report['failures']), 'errors': int(report['errors']),
                'skipped_count': None, 'status': report['status'],
                'direct_tests': report['legacy_direct_tests']}
    except (OSError, KeyError, TypeError, ValueError) as error:
        return {'tests_run': 0, 'report_error': str(error)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join((str(ROOT.parent), str(ROOT), str(ROOT / 'src'), str(ROOT / 'scripts'),
                                       str(ROOT / 'tests' / 'engine')))
    output = Path(args.out).resolve(); output.mkdir(parents=True, exist_ok=False)
    commands = []
    for group, files in collect_test_groups(ROOT):
        evidence = output / ((group.replace('/', '-') if group != '.' else 'root') + '.xml')
        commands.append((group, [sys.executable, '-m', 'pytest', '-q',
                                *(str(p) for p in files), f'--junitxml={evidence}'], evidence))
    legacy_evidence = output / 'legacy-audit.json'
    commands.append(('legacy-audit', [sys.executable, 'scripts/verify.py',
                                     '--report', str(legacy_evidence)], legacy_evidence))
    node_tests = sorted(str(p.relative_to(ROOT)) for folder in ('foundation', 'operations')
                        for p in (ROOT / 'tests' / folder).glob('*.test.mjs'))
    node_tests += sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'tests').glob('*.test.mjs'))
    commands.append(('node', ['node', '--test', '--test-reporter=tap', *node_tests], None))
    reports = []
    for group, command, evidence in commands:
        run = subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True)
        log = run.stdout + run.stderr
        log_path = output / ((group.replace('/', '-') if group != '.' else 'root') + '.log')
        log_path.write_text(log, encoding='utf-8')
        if group == 'node':
            counts = read_node_report(log)
            passed = verification_passed(run.returncode, counts)
        elif group == 'legacy-audit':
            counts = read_legacy_report(evidence)
            # This auxiliary verifier reports direct checks and unittest counts,
            # but no skip count. The complete pytest groups above enforce zero
            # skips for those same Python tests using their JUnit evidence.
            passed = (verification_passed(run.returncode, {**counts, 'skipped_count': 0})
                      and counts.get('status') == 'PASS')
        else:
            counts = read_pytest_report(evidence)
            passed = verification_passed(run.returncode, counts)
        reports.append({'group': group, 'exit_code': run.returncode, **counts,
                        'passed': passed, 'log': log_path.name,
                        'skipped': ([] if counts.get('skipped_count') is None
                                    else [counts['skipped_count']]),
                        'evidence': evidence.name if evidence else None})
        print(json.dumps(reports[-1]), flush=True)
        if not passed:
            print(log[-8000:], file=sys.stderr)
    sources = {p for folder in ('src', 'scripts', 'tests', 'audit')
               for p in (ROOT / folder).rglob('*')
               if p.is_file() and p.suffix in {'.py', '.mjs'}}
    sources.update(ROOT.glob('*.py'))
    source_files = {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest()
                    for p in sorted(sources)}
    report = {'schema': 'prism.ops.software_verification/v1',
              'observed_at': datetime.now(timezone.utc).isoformat(), 'groups': reports,
              'passed': all(r['passed'] for r in reports),
              'source_file_count': len(source_files),
              'source_tree_sha256': sha256(json.dumps(source_files, sort_keys=True).encode()).hexdigest(),
              'count_scope': ('disjoint pytest test cases, including skipped cases; native subtests '
                              'counted separately; legacy-audit repeats its unittest and direct '
                              'checks with skip count unavailable; Node TAP test cases'),
              'independent_model_executions': 0, 'live_pre_day_publications': 0,
              'official_forward_settlements': 0, 'production_deployed': False}
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
