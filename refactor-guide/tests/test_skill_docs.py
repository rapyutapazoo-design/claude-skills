"""refactor-guide の文書の構造と、文書中の控え・復元の例を検証する。標準ライブラリのみ。"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL = SKILL_DIR / "SKILL.md"
BACKUP_DOC = SKILL_DIR / "references" / "backup-restore.md"
EXAMPLES = ["make-backup-dir", "list-git", "list-nogit", "backup",
            "record-new", "restore", "verify", "cleanup"]

FORBIDDEN_GIT = re.compile(
    r"\bgit(?:\s+(?:-[Cc]\s+(?:\"[^\"]*\"|'[^']*'|<[^>]*>|\S+)|--[\w=-]+))*\s+"
    r"(add|commit|push|merge|rebase|reset|checkout|switch|restore|stash|clean|init|rm|mv)\b")
NEGATION = re.compile("しない|使わない|せず|禁止")


def read(p):
    return p.read_text(encoding="utf-8")


def git_violations(text):
    """コードブロック内の禁止コマンドと、否定の語がない本文の行を返す。"""
    bad, fenced = [], False
    for no, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if FORBIDDEN_GIT.search(line) and (fenced or not NEGATION.search(line)):
            bad.append((no, line))
    return bad


def frontmatter():
    m = re.match(r"---\n(.*?)\n---\n", read(SKILL), re.S)
    return m.group(1).splitlines()


def field(name):
    values = [l.split(":", 1)[1].strip() for l in frontmatter() if l.startswith(name + ":")]
    assert len(values) == 1, (name, values)
    return values[0]


class DocTest(unittest.TestCase):
    def test_frontmatter(self):
        self.assertEqual(field("name"), SKILL_DIR.name)
        self.assertEqual(field("disable-model-invocation"), "false")
        self.assertEqual(len(frontmatter()), 3, "description は1行")
        d = field("description")
        self.assertLessEqual(len(d), 1024)
        self.assertNotIn(": ", d)
        self.assertNotIn(" #", d)
        for word in ["リファクタリングして", "コードを整理して", "〜してください", "今回の発話",
                     "起動しない", "質問", "説明", "相談", "言及", "ツール結果", "コード以外",
                     "auto-flow", "consultant-mode", "plan-creator", "git-workflow", "safe-push",
                     "検討", "解除フレーズ", "計画書を作成して"]:
            self.assertIn(word, d)

    def test_references_both_directions(self):
        referenced = set(re.findall(r"(?:references|assets)/[\w.-]+\.\w+", read(SKILL)))
        existing = {p.relative_to(SKILL_DIR).as_posix()
                    for d in ("references", "assets")
                    for p in (SKILL_DIR / d).rglob("*") if p.is_file() and p.name != ".DS_Store"}
        self.assertEqual(referenced, existing)
        self.assertEqual(len(existing), 3)

    def test_size(self):
        self.assertLessEqual(len(read(SKILL).splitlines()), 150)
        self.assertLessEqual(SKILL.stat().st_size, 10240)
        for p in (SKILL_DIR / "references").glob("*.md"):
            self.assertLessEqual(p.stat().st_size, 10240, p.name)

    def test_no_forbidden_git(self):
        docs = [SKILL] + sorted(SKILL_DIR.glob("references/*.md")) + sorted(SKILL_DIR.glob("assets/*.md"))
        for p in docs:
            self.assertEqual(git_violations(read(p)), [], p.name)
        lines = [l for l in read(SKILL).splitlines() if "`git stash` / `reset`" in l]
        self.assertTrue(lines)
        for l in lines:
            self.assertRegex(l, NEGATION)

    def test_checker_detects_bad_samples(self):
        for bad in ["```bash\ngit add .\n```", "```bash\ngit -C \"$REPO\" reset --hard\n```",
                    "```\ngit -C <dir> stash\n```", "```bash\n# 使わない git clean\n```",
                    "失敗したら git checkout で戻します。", "`git stash` / `reset` を使います。"]:
            self.assertTrue(git_violations(bad), bad)
        self.assertEqual(git_violations("`git init` はしません。せず\n```\ngit -C x ls-files\n```"), [])

    def test_handoff_to_git_workflow(self):
        text = read(SKILL)
        for word in ["~/.claude/skills/git-workflow/SKILL.md", "モードB", "コミットとプッシュが一続き",
                     ".claude/skills/...", "実際のフォルダを基準に読み替え", "git-workflow がなければ"]:
            self.assertIn(word, text)

    def test_non_git(self):
        line = next(l for l in read(SKILL).splitlines() if "Git リポジトリでなければ、履歴" in l)
        for word in ["履歴が残らない", "`git init` はせず", "git-workflow にも渡しません"]:
            self.assertIn(word, line)


def examples():
    found = re.findall(r"<!-- example:([\w-]+) -->\n```bash\n(.*?)\n```", read(BACKUP_DOC), re.S)
    names = [n for n, _ in found]
    assert sorted(names) == sorted(EXAMPLES), names
    return dict(found)


def snapshot(root):
    """ファイルとリンクの一覧。内容・権限・リンク先を含む。"""
    out = {}
    for base, dirs, files in os.walk(root):
        if ".git" in dirs:
            dirs.remove(".git")
        for n in files + [d for d in dirs if os.path.islink(os.path.join(base, d))]:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                out[rel] = ("link", os.readlink(p))
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", f.read(), stat.S_IMODE(os.stat(p).st_mode))
    return out


def write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


class RestoreCases:
    SHELL = None

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="整理 テスト "))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "対象 repo")
        os.makedirs(self.repo)
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        empty = os.path.join(self.tmp, "empty.gitconfig")
        open(empty, "w").close()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=home, ZDOTDIR=home, TMPDIR=self.tmp,
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=empty)
        self.blocks = examples()
        self.used = set()

    def run_block(self, name, ok=True, **extra):
        env = dict(self.env, REPO=self.repo, **extra)
        r = subprocess.run(self.SHELL + ["-c", self.blocks[name]], env=env, cwd=self.tmp,
                           capture_output=True, text=True, timeout=30)
        self.used.add(name)
        if ok:
            self.assertEqual(r.returncode, 0, (name, r.stdout, r.stderr))
        else:
            self.assertNotEqual(r.returncode, 0, (name, r.stdout, r.stderr))
        return r.stdout

    def p(self, rel):
        return os.path.join(self.repo, rel)

    def make_tree(self):
        for rel in ["keep.txt", "src/日本語 の 名前.py", "-dash.txt", "del.txt",
                    "ren.txt", "to_dir", "to_link", "deep/only/one.txt"]:
            write(self.repo, rel, "original " + rel + "\n")
        write(self.repo, "run.sh", "#!/bin/sh\n")
        os.chmod(self.p("run.sh"), 0o755)
        os.symlink("keep.txt", self.p("link"))

    def refactor(self):
        write(self.repo, "keep.txt", "changed\n")
        write(self.repo, "src/日本語 の 名前.py", "changed\n")
        write(self.repo, "-dash.txt", "changed\n")
        os.chmod(self.p("run.sh"), 0o644)
        os.remove(self.p("del.txt"))
        os.rename(self.p("ren.txt"), self.p("renamed 後.txt"))
        os.remove(self.p("to_dir"))
        write(self.repo, "to_dir/a/inner.txt", "new\n")
        os.remove(self.p("to_link"))
        os.symlink("keep.txt", self.p("to_link"))
        os.remove(self.p("link"))
        os.symlink("run.sh", self.p("link"))
        shutil.rmtree(self.p("deep"))
        write(self.repo, "-new.txt", "new\n")

    def cycle(self, lister):
        bk = self.run_block("make-backup-dir").strip()
        self.assertEqual(os.path.dirname(bk), self.tmp)
        self.run_block(lister, BK=bk)
        self.run_block("backup", BK=bk)
        before = snapshot(self.repo)
        self.refactor()
        self.run_block(lister, BK=bk, LIST=os.path.join(bk, "after.txt"))
        self.run_block("record-new", BK=bk)
        write(self.repo, "test_output.log", "after record\n")
        self.run_block("verify", ok=False, BK=bk)
        self.run_block("restore", BK=bk)
        self.run_block("verify", BK=bk)
        after = snapshot(self.repo)
        self.assertEqual(after.pop("test_output.log")[1], b"after record\n")
        return bk, before, after

    def test_git_repo(self):
        def git(*args):
            subprocess.run(["git", "-C", self.repo] + list(args), env=self.env,
                           check=True, capture_output=True, timeout=30)
        git("init", "-q")
        self.make_tree()
        write(self.repo, ".gitignore", "secret.env\n*.log\n")
        write(self.repo, "secret.env", "keep me\n")
        git("add", "--", "keep.txt", "-dash.txt", "del.txt", "ren.txt", "run.sh", "link", "to_dir", ".gitignore")
        write(self.repo, "untracked 未追跡.txt", "u\n")
        bk, before, after = self.cycle("list-git")
        self.assertEqual(after, before)
        self.run_block("cleanup", BK=bk)
        self.assertFalse(os.path.exists(bk))
        self.assertEqual(self.used, set(EXAMPLES) - {"list-nogit"})

    def test_non_git_folder(self):
        self.make_tree()
        write(self.repo, "node_modules/pkg/index.js", "dep\n")
        bk = self.run_block("make-backup-dir").strip()
        self.run_block("list-nogit", BK=bk)
        with open(os.path.join(bk, "targets.txt"), encoding="utf-8") as f:
            self.assertNotIn("node_modules", f.read())
        bk, before, after = self.cycle("list-nogit")
        self.assertEqual(after, before)
        self.assertFalse(os.path.exists(os.path.join(bk, "files", "node_modules")))
        self.run_block("cleanup", BK=bk)

    def test_hand_written_list(self):
        write(self.repo, "a.txt", "1\n")
        bk = self.run_block("make-backup-dir").strip()
        with open(os.path.join(bk, "targets.txt"), "w") as f:
            f.write("a.txt\n./b.txt")  # 末尾の改行なし
        self.run_block("backup", BK=bk)
        os.rename(self.p("a.txt"), self.p("b.txt"))
        self.run_block("record-new", BK=bk)
        self.run_block("restore", BK=bk)
        self.run_block("verify", BK=bk)
        self.assertEqual(sorted(os.listdir(self.repo)), ["a.txt"])
        self.run_block("backup", ok=False, BK=bk)  # 控えの上書きはしない

    def test_bad_lines_and_unmarked_folder(self):
        write(self.tmp, "outside.txt", "o\n")
        for line in ["../outside.txt", "./a/../../outside.txt", os.path.join(self.tmp, "outside.txt")]:
            bk = self.run_block("make-backup-dir").strip()
            with open(os.path.join(bk, "targets.txt"), "w", encoding="utf-8") as f:
                f.write(line + "\n")
            self.run_block("backup", ok=False, BK=bk)
            for name, text in [("existed.txt", ""), ("new.txt", line + "\n")]:
                with open(os.path.join(bk, name), "w", encoding="utf-8") as f:
                    f.write(text)
            self.run_block("restore", ok=False, BK=bk)
            self.assertTrue(os.path.exists(os.path.join(self.tmp, "outside.txt")), line)
        plain = os.path.join(self.tmp, "plain")
        write(plain, "f", "x")
        self.run_block("cleanup", ok=False, BK=plain)
        self.assertTrue(os.path.exists(os.path.join(plain, "f")))


class BashRestoreTest(RestoreCases, unittest.TestCase):
    SHELL = ["/bin/bash"]


@unittest.skipUnless(shutil.which("zsh"), "zsh がない")
class ZshRestoreTest(RestoreCases, unittest.TestCase):
    SHELL = [shutil.which("zsh") or "zsh", "-f"]


if __name__ == "__main__":
    unittest.main()
