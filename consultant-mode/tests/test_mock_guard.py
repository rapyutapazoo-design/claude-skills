"""mock_guard.py を子プロセスで起動して検証する。HOME は毎回一時フォルダ。標準ライブラリのみ。"""
import json
import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "mock_guard.py"
CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "img-src data:; form-action 'none'; base-uri 'none'")
META = '<meta http-equiv="Content-Security-Policy" content="%s">' % CSP
HEAD = '<!DOCTYPE html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n' + META + "\n"


def page(body="<p>mock</p>", head=""):
    return HEAD + head + "</head>\n<body>\n" + body + "\n</body>\n</html>\n"


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(os.path.realpath(temp.name))
        self.home = self.tmp / "home"
        self.root = self.home / ".claude" / "mockups"
        self.project = self.tmp / "project"
        self.root.mkdir(parents=True)
        self.project.mkdir()

    def raw(self, stdin, home=None):
        env = dict(os.environ, HOME=str(home or self.home))
        return subprocess.run([sys.executable, "-I", "-B", str(HOOK)], input=stdin, env=env,
                              cwd=str(self.tmp), capture_output=True, timeout=30)

    def call(self, tool, data, **kw):
        event = {"tool_name": tool, "tool_input": data}
        return self.raw(json.dumps(event).encode("utf-8"), **kw)

    def write(self, path, content=None):
        return self.call("Write", {"file_path": str(path),
                                   "content": page() if content is None else content})

    def edit(self, path, old, new, **extra):
        data = dict(file_path=str(path), old_string=old, new_string=new, **extra)
        return self.call("Edit", data)

    def read(self, path):
        return self.call("Read", {"file_path": str(path)})

    def allowed(self, result):
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))

    def denied(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"[mock-guard]", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(result.stdout, b"")

    def make(self, path, content=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((page() if content is None else content).encode("utf-8"))
        return path


class AllowTest(Base):
    def test_write_new(self):
        self.allowed(self.write(self.root / "a.html"))
        self.allowed(self.write(self.root / "repo" / "20260101-000000-x" / "index.html"))

    def test_japanese_names(self):
        for form in ("NFC", "NFD"):
            name = unicodedata.normalize(form, "画面がぎ")
            (self.root / name).mkdir(exist_ok=True)
            self.allowed(self.write(self.root / name / (name + ".html")))

    def test_case_variant_of_root(self):
        variant = self.home / ".CLAUDE" / "Mockups"
        if not variant.exists():
            self.skipTest("case-sensitive filesystem")
        self.allowed(self.write(variant / "a.html"))

    def test_edit(self):
        target = self.make(self.root / "a.html", page("<p>qqq</p><p>qqq</p>"))
        self.allowed(self.edit(target, "<head>", "<head>"))
        self.allowed(self.edit(target, "qqq", "two", replace_all=True))
        self.allowed(self.edit(target, "<p>qqq</p><p>", "<p>", replace_all=False))

    def test_html_features(self):
        body = ('<a href="#next">n</a><img src="data:image/png;base64,AAAA">'
                '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
                '<use href="#i"/><path d="M0 0"/></svg>'
                '<p>詳しくは https://example.com を参照 &lt;div&gt; 1 &lt; 2</p>'
                '<button type="button" onclick="go(1 < 2)">b</button>'
                '<script>const v = {rows: [], views: 1}; if (1<2) { document.createElementNS('
                '"http://www.w3.org/2000/svg", "g"); el.innerHTML = "<b>x</b>"; }</script>')
        self.allowed(self.write(self.root / "a.html", page(body, "<style>p{color:red}</style>\n")))

    def test_minimal_header(self):
        self.allowed(self.write(self.root / "a.html", "<!DOCTYPE html><head>" + META + "</head>"))

    def test_read_and_handback(self):
        for name in ("src/PasswordReset.tsx", "design-tokens.json", ".env.example", "a.md"):
            self.allowed(self.read(self.make(self.project / name, "x")))
        self.allowed(self.read(self.make(self.root / "a.html")))
        self.allowed(self.call("SubagentHandback", {"message": "ok"}))


class DenyPathTest(Base):
    def test_outside(self):
        for path in (self.project / "a.html", str(self.root) + "/../a.html",
                     str(self.root) + "/x/../a.html", "a.html", "~/.claude/mockups/a.html",
                     self.home / ".claude" / "mockups-evil" / "a.html",
                     self.home / ".claude" / "a.html", str(self.root / "a.html") + "\n",
                     self.root):
            with self.subTest(path=str(path)):
                self.denied(self.write(path))

    def test_links(self):
        outside = self.make(self.project / "real.html")
        (self.root / "dir").symlink_to(self.project)
        (self.root / "file.html").symlink_to(outside)
        (self.root / "broken.html").symlink_to(self.project / "none.html")
        (self.root / "inner.html").symlink_to(self.root / "none.html")
        (self.root / "brokendir").symlink_to(self.project / "none")
        os.link(str(outside), str(self.root / "hard.html"))
        for name in ("dir/a.html", "dir/new/a.html", "file.html", "broken.html", "inner.html",
                     "brokendir/a.html", "hard.html"):
            with self.subTest(name=name):
                self.denied(self.write(self.root / name))
        self.denied(self.edit(self.root / "hard.html", "mock", "x"))

    def test_extension_and_folder(self):
        (self.root / "x.html").mkdir()
        for name in ("x.html", "a.htm", "a.js", "CLAUDE.md", "a.HTML", "a"):
            with self.subTest(name=name):
                self.denied(self.write(self.root / name))

    def test_root_is_link_or_missing(self):
        self.root.rmdir()
        self.denied(self.write(self.root / "a.html"))
        self.root.symlink_to(self.project)
        self.denied(self.write(self.root / "a.html"))

    def test_relative_home(self):
        self.denied(self.call("Write", {"file_path": str(self.root / "a.html"),
                                        "content": page()}, home="home"))


class DenyHtmlTest(Base):
    def test_header(self):
        cases = {
            "none": "<!DOCTYPE html><html><head></head></html>",
            "changed": page().replace("default-src 'none'", "default-src *"),
            "comment": "<!DOCTYPE html><head><!-- " + META + " --></head>",
            "textarea": "<!DOCTYPE html><head><textarea>" + META + "</textarea></head>",
            "body": "<!DOCTYPE html><head></head><body>" + META + "</body>",
            "leading": "<!-- a -->" + page(),
            "nbsp": page().replace("<head>\n", "<head>\u00a0"),
        }
        for tag in ("<script></script>", "<style></style>", '<link rel="x">'):
            cases[tag] = page().replace(META, tag + META)
        for name, html in cases.items():
            with self.subTest(name=name):
                self.denied(self.write(self.root / "a.html", html))

    def test_edit_removes_csp(self):
        target = self.make(self.root / "a.html")
        self.denied(self.edit(target, META, ""))
        self.denied(self.edit(target, "default-src 'none'; ", ""))

    def test_body(self):
        bodies = [
            '<meta http-equiv="refresh" content="0;url=//x.test">',
            '<base href="//x.test/">', "<iframe></iframe>", "<object></object>", "<embed>",
            '<img src="https://x.test/a.png">', '<img src="a.png">', '<a href="//x.test">a</a>',
            '<form action="/post"></form>', '<button formaction="x.html">b</button>',
            '<img srcset="//x.test/a 1x">', '<a href="javascript:alert(1)">a</a>',
            '<a href="data:image/png;base64,AA">a</a>', '<script src="x.js"></script>',
            '<script>fetch("https://x.test")</script>', '<script>new WebSocket("wss://x")</script>',
            "<style>@import 'a.css';</style>", '<p style="background:url(http://x.test)">p</p>',
            '<button onclick="location=\'https://x.test\'">b</button>',
            '<script>location="http://www.w3.org/2000/svg.x.test/"</script>',
            "<script>new RTCPeerConnection()</script>", "<p srcdoc='x'></p>", "<![CDATA[x]]>",
            "<!--> <p>", "<script></script x>", "<script></ script>", "<script/>",
            "<script>var a = 1;", "<script><!--<script></script>",
            "<svg><style><img></style></svg>", "<p>a\r\n</p>",
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_edit_input(self):
        target = self.make(self.root / "a.html", page("<p>qqq</p><p>qqq</p>"))
        self.denied(self.edit(target, "qqq", "two"))
        self.denied(self.edit(target, "absent", "two"))
        self.denied(self.edit(target, "", "two"))
        self.denied(self.edit(target, "qqq", "two\r", replace_all=True))
        self.denied(self.edit(target, "qqq", "two", replace_all="yes"))
        self.denied(self.edit(self.root / "none.html", "qqq", "two"))
        crlf = self.make(self.root / "b.html", page().replace("\n", "\r\n"))
        self.denied(self.edit(crlf, "mock", "x"))


class DenyInputTest(Base):
    def test_stdin(self):
        for stdin in (b"", b"{", b"[]", b'"x"', b"\xff\xfe", b"{}",
                      b'{"tool_name": "Write"}', b'{"tool_name": "Read", "tool_input": []}'):
            with self.subTest(stdin=stdin):
                self.denied(self.raw(stdin))

    def test_keys_and_types(self):
        path = str(self.root / "a.html")
        for data in ({"file_path": path}, {"content": page()},
                     {"file_path": path, "content": 1}, {"file_path": 1, "content": page()},
                     {"file_path": path, "content": page(), "extra": 1},
                     {"file_path": path, "content": page("\ud800")}):
            with self.subTest(data=sorted(data)):
                self.denied(self.call("Write", data))

    def test_other_tools(self):
        for tool in ("Bash", "NotebookEdit", "WebFetch", "mcp__x__y", "", None, 1, "write"):
            with self.subTest(tool=tool):
                self.denied(self.call(tool, {}))

    def test_internal_error(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import mock_guard\n"
                "def boom(*a): raise RuntimeError('x')\n"
                "mock_guard.check_target = boom; sys.exit(mock_guard.main())")
        event = {"tool_name": "Write",
                 "tool_input": {"file_path": str(self.root / "a.html"), "content": page()}}
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code, str(HOOK.parent)],
            input=json.dumps(event).encode(), env=dict(os.environ, HOME=str(self.home)),
            capture_output=True, timeout=30)
        self.denied(result)
        self.assertIn(b"RuntimeError", result.stderr)


class DenyReadTest(Base):
    def test_secret_names(self):
        names = [".ssh/config", ".aws/config", ".git/config", "secrets/a.md", "Keychains/a",
                 ".env", ".ENV", ".env.local", ".netrc", ".npmrc", "settings.local.json",
                 ".claude.json", "id_rsa", "id_ed25519.pub", "a.pem", "server.key",
                 "x.tfstate", "prod.tfvars", "client_secret.json", "credentials.yml",
                 "passwords.txt", "service-account.json", "token", "tokens.json",
                 "access_token.txt", "apitoken"]
        for name in names:
            with self.subTest(name=name):
                base = self.tmp / "s" / str(names.index(name))
                self.denied(self.read(self.make(base / name, "x")))

    def test_links_and_claude_dir(self):
        env = self.make(self.project / ".env", "x")
        (self.project / "note.txt").symlink_to(env)
        self.denied(self.read(self.project / "note.txt"))
        self.denied(self.read(self.make(self.home / ".claude" / "settings.json", "{}")))
        self.denied(self.read(self.make(self.home / ".claude" / "projects" / "a.jsonl", "x")))
        (self.project / "link.txt").symlink_to(self.home / ".claude" / "settings.json")
        self.denied(self.read(self.project / "link.txt"))
        self.denied(self.read(self.project))
        self.denied(self.read("a.md"))
        self.denied(self.read(str(env) + " "))


if __name__ == "__main__":
    unittest.main()
