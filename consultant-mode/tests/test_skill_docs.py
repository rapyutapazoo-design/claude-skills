"""consultant-mode の文書とエージェント定義を検証する。標準ライブラリのみ。"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL = SKILL_DIR / "SKILL.md"
AGENT = SKILL_DIR / "agents" / "consultant-mockup.md"
HOOK = SKILL_DIR / "hooks" / "mock_guard.py"


def read(p):
    return p.read_text(encoding="utf-8")


def split(p):
    m = re.match(r"---\n(.*?)\n---\n(.*)", read(p), re.S)
    return m.group(1), m.group(2)


def field(p, name):
    values = [l.split(":", 1)[1].strip() for l in split(p)[0].splitlines()
              if l.startswith(name + ":")]
    assert len(values) == 1, (name, values)
    return values[0]


class SkillDocTest(unittest.TestCase):
    def test_frontmatter(self):
        self.assertEqual(field(SKILL, "name"), SKILL_DIR.name)
        self.assertEqual(field(SKILL, "model"), "opus")
        self.assertEqual(len(split(SKILL)[0].splitlines()), 4, "description は1行")
        d = field(SKILL, "description")
        self.assertLessEqual(len(d), 1024)
        self.assertNotIn(": ", d)
        self.assertNotIn(" #", d)
        for word in ["consultant-mockup", "~/.claude/mockups/", "解除しない"]:
            self.assertIn(word, d)

    def test_references_both_directions(self):
        referenced = set(re.findall(r"references/[\w.-]+\.\w+", read(SKILL)))
        existing = {p.relative_to(SKILL_DIR).as_posix()
                    for p in (SKILL_DIR / "references").iterdir()
                    if p.is_file() and p.name != ".DS_Store"}
        self.assertEqual(referenced, existing)

    def test_mockup_conditions(self):
        text = read(SKILL)
        for phrase in ["`consultant-mockup` と完全に一致する名前",
                       "`consultant-mockup` が一覧に無ければ無効で、従来どおり書き込みは禁止",
                       "代用しない", "自律モード（auto-flow の検討・検証・計画など）でこの SKILL.md を参照する場合は対象外",
                       "例外は次の2つだけ"]:
            self.assertIn(phrase, text)

    def test_release_triggers(self):
        text = read(SKILL_DIR / "references" / "release_triggers.md")
        for phrase in ["無効なときはこの節を適用しない",
                       "| 「モックを作って」「モックの色を修正して」 | 継続 |",
                       "| モックの話題中の「ここを修正して」 | モックへの指示として継続 |",
                       "| 「このモックのとおり実装して」「本番に反映して」 | 採用案を保存して解除 |",
                       "| 対象が曖昧"]:
            self.assertIn(phrase, text)


class AgentTest(unittest.TestCase):
    def test_frontmatter(self):
        head = split(AGENT)[0]
        self.assertEqual(field(AGENT, "name"), AGENT.stem)
        self.assertEqual(field(AGENT, "tools"), "Read, Write, Edit")
        self.assertEqual(field(AGENT, "omitClaudeMd"), "true")
        for line in ['    - matcher: "*"', "          onFailure: block"]:
            self.assertIn(line, head.splitlines())
        self.assertIn('hooks/mock_guard.py" || exit 2', head)
        self.assertIn("python3 -I -B ", head)
        for key in ("mcpServers", "memory", "skills", "permissionMode"):
            self.assertIsNone(re.search(r"^\s*%s\s*:" % key, head, re.M), key)

    def test_header_passes_hook(self):
        blocks = re.findall(r"```html\n(.*?)```", split(AGENT)[1], re.S)
        self.assertEqual(len(blocks), 1)
        with tempfile.TemporaryDirectory() as temp:
            home = Path(os.path.realpath(temp))
            (home / ".claude" / "mockups").mkdir(parents=True)
            event = {"tool_name": "Write", "tool_input": {
                "file_path": str(home / ".claude" / "mockups" / "a.html"),
                "content": blocks[0] + "</head>\n<body></body>\n</html>\n"}}
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(HOOK)], input=json.dumps(event).encode(),
                env=dict(os.environ, HOME=str(home)), capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_project_agents(self):
        self.assertFalse((SKILL_DIR.parent / ".claude" / "agents").exists())


if __name__ == "__main__":
    unittest.main()
