"""SKILL.md の段階読み込み構造（本体と references/）を固定するテスト。標準ライブラリのみ。"""
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "SKILL.md"
REF = SKILL.parent / "references"


def body():
    return SKILL.read_text(encoding="utf-8")


class SkillDocsTests(unittest.TestCase):
    def test_references_exist(self):
        names = set(re.findall(r"references/([A-Za-z0-9_\-]+\.md)", body()))
        self.assertTrue(names, "SKILL.md が references/*.md を1つも参照していない")
        missing = sorted(n for n in names if not (REF / n).is_file())
        self.assertEqual(missing, [], "本体が参照する references が存在しない: %s" % missing)

    def test_no_orphan_references(self):
        text = body()
        m = re.search(r"## 参照ファイルの読み込み規則(.*?)\n---", text, re.S)
        self.assertIsNotNone(m, "「参照ファイルの読み込み規則」の節が無い")
        section = m.group(1)
        files = sorted(p.name for p in REF.glob("*.md"))
        self.assertEqual(len(files), 7, "references/ のファイルは7つのはず: %s" % files)
        orphans = [f for f in files if f not in section]
        self.assertEqual(orphans, [], "索引表に載っていない references: %s" % orphans)

    def test_frontmatter_hooks(self):
        text = body()
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(m, "frontmatter が無い")
        fm = m.group(1)
        self.assertIn("name: auto-flow", fm)
        self.assertRegex(fm, r"(?m)^description: \S")
        for word in ("hooks:", "PreToolUse", "af_guard.py"):
            self.assertIn(word, fm, "frontmatter に %s が無い" % word)

    def test_required_phrases(self):
        text = body()
        phrases = ["## [0] 起動", "原文照合", "## [7] マージ判定ゲート", "サブエージェントにしない",
                   "停止条件", "main/master への push・merge・commit 禁止", "reviewed_head",
                   "plan_sha256", "--no-verify", "## 再開・中止"]
        phrases += ["| **G%d** |" % i for i in range(1, 9)]
        missing = [p for p in phrases if p not in text]
        self.assertEqual(missing, [], "SKILL.md に必須の語句が無い: %s" % missing)

    def test_size_limit(self):
        size = len(SKILL.read_bytes())
        self.assertLessEqual(size, 22000, "SKILL.md が肥大化している: %d バイト" % size)


if __name__ == "__main__":
    unittest.main()
