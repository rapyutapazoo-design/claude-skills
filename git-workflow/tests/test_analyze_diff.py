"""analyze_diff.py の回帰テスト（標準ライブラリのみ）。

実行: リポジトリ直下で
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s git-workflow/tests -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "analyze_diff.py"


def load_module():
    spec = importlib.util.spec_from_file_location("analyze_diff_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="analyze_diff_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        empty_cfg = os.path.join(self.tmp, "gitconfig")
        Path(empty_cfg).write_text("")
        self.env = dict(os.environ)
        self.env.update({
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": empty_cfg,
            "HOME": self.home,
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
        })
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=self.repo, env=self.env,
                       check=True, capture_output=True)

    def write(self, rel, text):
        p = Path(self.repo, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def commit_all(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    def run_script(self):
        r = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.repo, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class AnalyzeDiffTests(RepoCase):
    def test_first_line_unstaged_modification(self):
        self.write("auto-flow/SKILL.md", "a\n")
        self.commit_all()
        self.write("auto-flow/SKILL.md", "b\n")
        out = self.run_script()
        first = out["changed_files"][0]
        self.assertEqual(first["path"], "auto-flow/SKILL.md")
        self.assertIsNone(first["staged"])
        self.assertEqual(first["unstaged"], "M")
        self.assertEqual(first["extension"], "md")

    def test_mixed_statuses(self):
        self.write("a.txt", "1\n")
        self.write("b.txt", "1\n")
        self.write("c.txt", "1\n")
        self.write("old.txt", "keep me please\n")
        self.commit_all()
        self.write("a.txt", "2\n")
        self.git("add", "a.txt")            # staged M
        self.write("b.txt", "2\n")
        self.git("add", "b.txt")
        self.write("b.txt", "3\n")          # MM
        self.git("mv", "old.txt", "new.txt")  # R
        self.write("d/e.txt", "x\n")        # ??
        out = self.run_script()
        by_path = {f["path"]: f for f in out["changed_files"]}
        self.assertEqual(by_path["a.txt"]["staged"], "M")
        self.assertIsNone(by_path["a.txt"]["unstaged"])
        self.assertEqual(by_path["b.txt"]["staged"], "M")
        self.assertEqual(by_path["b.txt"]["unstaged"], "M")
        self.assertEqual(by_path["new.txt"]["staged"], "R")
        self.assertNotIn("old.txt", by_path)
        self.assertEqual(by_path["d/"]["staged"], "?")
        self.assertEqual(by_path["d/"]["unstaged"], "?")
        self.assertEqual(out["file_count"], 4)

    def test_non_ascii_and_space_paths(self):
        self.write("日本語 ファイル.md", "x\n")
        out = self.run_script()
        self.assertEqual([f["path"] for f in out["changed_files"]], ["日本語 ファイル.md"])

    def test_parse_porcelain_z_unit(self):
        mod = load_module()
        files = mod.parse_porcelain_z(" M a\0R  new\0old\0?? d/\0")
        self.assertEqual(len(files), 3)
        self.assertEqual(files[0], {"path": "a", "staged": None, "unstaged": "M", "extension": "none"})
        self.assertEqual(files[1]["path"], "new")
        self.assertEqual(files[1]["staged"], "R")
        self.assertEqual(files[2]["path"], "d/")
        self.assertEqual(files[2]["staged"], "?")

    def test_parse_porcelain_z_unstaged_rename(self):
        # `git add -N` 済みファイルの作業ツリーでのリネームは Y 側が R になる
        mod = load_module()
        files = mod.parse_porcelain_z(" R new\0old\0 M b\0")
        self.assertEqual([f["path"] for f in files], ["new", "b"])
        self.assertEqual(files[0]["unstaged"], "R")
        self.assertIsNone(files[0]["staged"])
        files = mod.parse_porcelain_z(" C new\0old\0")
        self.assertEqual([f["path"] for f in files], ["new"])


if __name__ == "__main__":
    unittest.main()
