"""refactor-guide の文書の構造と、文書中のコマンドを検証する。標準ライブラリのみ。"""
import re
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL = SKILL_DIR / "SKILL.md"
SCRIPT = SKILL_DIR / "scripts" / "backup.py"
PREFIX = "python3 <このスキルのフォルダ>/scripts/backup.py "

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

    def test_documented_commands_exist(self):
        def options(*args):
            r = subprocess.run([sys.executable, "-B", str(SCRIPT), *args, "--help"],
                               capture_output=True, text=True, timeout=30, check=True)
            return set(re.findall(r"--[a-z]+", r.stdout))

        used = set()
        for p in [SKILL] + sorted(SKILL_DIR.glob("*/*.md")):
            for line in read(p).splitlines():
                if "backup.py " not in line:
                    continue
                self.assertTrue(line.startswith(PREFIX), line)
                sub, *rest = line[len(PREFIX):].split()
                used.add(sub)
                self.assertLessEqual({w for w in rest if w.startswith("--")}, options(sub), line)
        self.assertEqual(used, {"start", "record", "restore", "cleanup"})

    def test_handoff_branches(self):
        text = read(SKILL)
        for pattern in ["レビューだけ → git-workflow のモードA", "コミット／プッシュ → git-workflow のモードB",
                        "safe-push の起動語がある → safe-push。先に対象ファイルのステージが必要",
                        "既存のテストファイルを変える場合も、先に控え"]:
            self.assertIn(pattern, text)


if __name__ == "__main__":
    unittest.main()
