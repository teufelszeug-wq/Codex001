import tempfile
import unittest
from pathlib import Path
from bootstrap_git import git, prepare


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        git('init', '-b', 'fixture', cwd=self.repo)
        entry = self.repo / 'prism/scripts/run_race_day.py'
        entry.parent.mkdir(parents=True)
        entry.write_text('# test fixture only\n')
        git('add', '.', cwd=self.repo)
        git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'fixture', cwd=self.repo)
        self.sha = git('rev-parse', 'HEAD', cwd=self.repo)
        self.cache = self.root / 'cache'
        self.url = self.repo.as_uri()

    def prepare(self, sha=None):
        return prepare(self.cache, sha or self.sha, self.url, 'fixture')

    def test_clone_and_reuse(self):
        tree, state = self.prepare()
        self.assertEqual(state, 'CLONED')
        self.assertEqual(self.prepare(), (tree, 'REUSED'))
        self.assertEqual(git('rev-parse', 'HEAD', cwd=tree), self.sha)

    def test_dirty_tree_is_preserved(self):
        tree, _ = self.prepare()
        file = tree / 'notes.txt'
        file.write_text('preserve')
        with self.assertRaisesRegex(ValueError, 'dirty'):
            self.prepare()
        self.assertEqual(file.read_text(), 'preserve')

    def test_wrong_commit_not_published(self):
        with self.assertRaisesRegex(ValueError, 'pinned commit'):
            self.prepare('0' * 40)
        self.assertFalse((self.cache / ('0' * 40)).exists())

    def test_wrong_origin_rejected(self):
        tree, _ = self.prepare()
        git('remote', 'set-url', 'origin', 'https://example.invalid/wrong', cwd=tree)
        with self.assertRaisesRegex(ValueError, 'origin mismatch'):
            self.prepare()

    def test_invalid_sha_no_cache(self):
        with self.assertRaises(ValueError):
            self.prepare('main')
        self.assertFalse(self.cache.exists())


if __name__ == '__main__':
    unittest.main()
