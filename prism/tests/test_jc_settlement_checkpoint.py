"""Regression tests for the production JC settlement authorization branch."""
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parents[1] / 'scripts' / 'run_race_day.py'

def check(checkpoint, version, race='20261129-JRA-TOKYO-12'):
    # Execute the actual production branch, not a duplicate implementation.
    import ast
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    matches = [n for n in ast.walk(tree) if isinstance(n, ast.If)
               and ast.unparse(n.test) == "path.name == '20261129-JRA-TOKYO-12'"]
    assert len(matches) == 1
    module = ast.Module(body=matches, type_ignores=[])
    exec(compile(module, str(SOURCE), 'exec'), dict(
        path=SimpleNamespace(name=race), version=version, re=re,
        checkpoint_path=None, read_json=lambda _: checkpoint))

class TestJCSettlementGate(unittest.TestCase):
    def test_cases(self):
        digest = 'a' * 64
        cp = dict(race_id='20261129-JRA-TOKYO-12', required_version=3,
                  archive_verified=True, settlement_authorized=True,
                  forecast_sha256=digest)
        version = dict(version=3, content_sha256=digest)
        check(cp, version)
        for patch in [dict(version=2), dict(version=4), dict(content_sha256='b'*64)]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                check(cp, dict(version, **patch))
        for patch in [dict(archive_verified=False), dict(settlement_authorized=False),
                      dict(required_version=True), dict(forecast_sha256=''),
                      dict(race_id='wrong')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                check(dict(cp, **patch), version)
        check({}, version, '20261129-JRA-TOKYO-11')

if __name__ == '__main__':
    unittest.main()
