"""Exercise the operational verifier against real pytest result artifacts."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import textwrap


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_operations.py"
SPEC = importlib.util.spec_from_file_location("verify_operations_under_test", SCRIPT)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


def run_pytest(directory, source):
    test_file = directory / "test_example.py"
    test_file.write_text(textwrap.dedent(source), encoding="utf-8")
    report = directory / "pytest.xml"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(test_file),
         "--junitxml", str(report)],
        cwd=directory, text=True, capture_output=True,
    )
    return result, verifier.read_pytest_report(report)


def test_pytest_evidence_counts_functions_parameters_and_unittest(tmp_path):
    result, counts = run_pytest(tmp_path, """
        import unittest
        import pytest

        def test_function():
            assert 2 + 2 == 4

        @pytest.mark.parametrize("value", [1, 2])
        def test_parameter(value):
            assert value > 0

        class MixedTests(unittest.TestCase):
            def test_method(self):
                for value in [1, 2]:
                    with self.subTest(value=value):
                        self.assertGreater(value, 0)
    """)
    assert result.returncode == 0, result.stdout + result.stderr
    assert counts["tests_run"] == 4
    assert counts["failures"] == counts["errors"] == counts["skipped_count"] == 0
    # Pytest 9 records native unittest subtests; older pytest records the
    # enclosing method only. Both versions must retain the same four cases.
    assert counts["subtests_run"] in (0, 2)
    assert verifier.verification_passed(result.returncode, counts)


def test_skipped_pytest_evidence_does_not_pass_verification(tmp_path):
    result, counts = run_pytest(tmp_path, """
        import pytest

        def test_unavailable_runtime():
            pytest.skip("required runtime is unavailable")
    """)
    assert result.returncode == 0, result.stdout + result.stderr
    assert counts["tests_run"] == 1
    assert counts["skipped_count"] == 1
    assert counts["failures"] == counts["errors"] == 0
    assert not verifier.verification_passed(result.returncode, counts)


def test_failed_pytest_evidence_does_not_pass_verification(tmp_path):
    result, counts = run_pytest(tmp_path, """
        def test_broken_contract():
            assert False, "the verifier must preserve a real failure"
    """)
    assert result.returncode == 1, result.stdout + result.stderr
    assert counts["tests_run"] == counts["failures"] == 1
    assert counts["errors"] == counts["skipped_count"] == 0
    assert not verifier.verification_passed(result.returncode, counts)


def test_missing_or_malformed_pytest_evidence_cannot_pass(tmp_path):
    missing = tmp_path / "missing.xml"
    malformed = tmp_path / "malformed.xml"
    malformed.write_text("<testsuites><testsuite", encoding="utf-8")
    inconsistent = tmp_path / "inconsistent.xml"
    inconsistent.write_text(
        '<testsuites><testsuite tests="0" failures="0" errors="0" '
        'skipped="0"><testcase classname="example" name="test_one" />'
        '</testsuite></testsuites>', encoding="utf-8",
    )
    for report in (missing, malformed, inconsistent):
        counts = verifier.read_pytest_report(report)
        assert counts.get("report_error")
        assert not verifier.verification_passed(0, counts)
        assert not verifier.verification_passed(0, counts, require_tests=False)
    empty = tmp_path / "empty.xml"
    empty.write_text(
        '<testsuites><testsuite tests="0" failures="0" errors="0" '
        'skipped="0" /></testsuites>', encoding="utf-8",
    )
    assert not verifier.verification_passed(0, verifier.read_pytest_report(empty))


def test_group_discovery_covers_python_tests_once(tmp_path):
    root = tmp_path / "tests"
    expected = [
        root / "test_root.py",
        root / "root_test.py",
        root / "operations" / "test_operation.py",
        root / "operations" / "nested" / "audit_test.py",
        root / "video" / "test_analysis.py",
    ]
    for path in expected:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def test_example():\n    pass\n", encoding="utf-8")
    (root / "helpers.py").write_text("", encoding="utf-8")
    groups = verifier.collect_test_groups(tmp_path)
    discovered = [path for _name, files in groups for path in files]
    assert set(discovered) == set(expected)
    assert len(discovered) == len(set(discovered))
    assert len({name for name, _files in groups}) == len(groups)
    assert all(files for _name, files in groups)
