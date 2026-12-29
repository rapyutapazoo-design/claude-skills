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

    def test_normal_mock_syntax(self):
        body = (
            '<svg viewBox="0 0 8 8"><title>図</title><desc>説明</desc><defs><linearGradient id="g">'
            '<stop offset="0"/></linearGradient></defs><g><rect fill="url(#g)"/>'
            '<text x="1">日本語 &amp; &#x3042;</text></g><a href="#a"><path d="M0 0" /></a>'
            '<set attributeName="fill" to="red"/></svg>\n'
            '<!-- 一覧の画面 -- 1 < 2 -->\n'
            '<img alt="1 < 2 &lt;b&gt;" src="data:image/svg+xml,%3Csvg%20xmlns=%27http://www.w3.org/'
            '2000/svg%27%3E%3C/svg%3E">\n'
            '<textarea rows=3 disabled>a < b</textarea>\n'
            '<script>for (let i = 0; i<3 && i >= 0; i++) { el.innerHTML = `<li title="x">${i}</li>`; }'
            '</script>')
        self.allowed(self.write(self.root / "a.html", page(body)))

    def test_scheme_like_keys(self):
        body = ('<script>const d={file: "a.pdf", size:3, http: 1, https:"ok", ws : 2, ftp:\'x\'};'
                'if (location.protocol === "https:" || p == `file:`) {}</script>')
        self.allowed(self.write(self.root / "a.html", page(body)))

    def test_allow_after_review2(self):
        body = ('<table><colgroup><col span="2"><col></colgroup><tr><td>a</td><td>b</td></tr>'
                '</table>\n<script>const d = {file: "a.pdf", other: {file:null}, p: "https:"};\n'
                'const e = {\n  file:\n    "a.pdf",\n  https:\n    "ok",\n\thttp:\t1,\n'
                '\tws:\n\t2};\nconst f = {profile:/a/, xhttps://c\n 1, xhttps:2};\n'
                'const g = "a\\nb" + "\\nprofile:x" + "http://www.w3.org/2000/svg";'
                '</script>')
        self.allowed(self.write(self.root / "a.html", page(body)))

    def test_script_types(self):
        types = ["", ' type=""', " type", ' type="text/javascript"', " type=application/javascript",
                 ' type="module"', ' TYPE=" Module "', ' type="application/json"',
                 ' type="text/java&#115;cript"']
        body = "".join("<script%s>[1]</script>" % kind for kind in types)
        body += ('<svg><script type="module">let a</script></svg>'
                 '<input type="text" name="preload" lang="ja"><p>preload</p>')
        self.allowed(self.write(self.root / "a.html", page(body)))

    def test_minimal_header(self):
        self.allowed(self.write(self.root / "a.html", "<!DOCTYPE html><head>" + META + "</head>"))

    def test_read_and_handback(self):
        for name in ("src/PasswordReset.tsx", "design-tokens.json", ".env.example", "a.md",
                     ".config/git-gh/a.yml", "gh/a.yml"):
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

    def test_parser_differences(self):
        link = '<a href="https://evil.test">x</a>'
        script = '<script>location="https://evil.test"</script>'
        bodies = [
            "<noscript><p title='</noscript>" + link + "'></p></noscript>",
            "<noscript><p title='</noscript>" + script + "'></p></noscript>",
            "<svg></math><title>" + link + "</title></svg>",
            '<svg></math><style><a href="&#104;ttps://evil.test">x</a></style></svg>',
            "<textarea><!--</textarea>" + link + "<!-- -->",
            "<title><!--</title>" + link + "<!-- -->",
            "<textarea><p title='</textarea>" + link + "'></p></textarea>",
            "<xmp><p title='</xmp>" + link + "'></p></xmp>",
            "<!-- -- ><script> -->" + link + "<!-- </script> -->",
            "<p title=\u00a0\"x href=https://evil.test y\">p</p>",
            "<p\u00a0title='x'>p</p>", "<p\x0ctitle='x'>p</p>", "<p title='x'id='y'>p</p>",
            "<p / title='x'>p</p>", "<p", "</ p>", "</p x>", "<?x>", "<!x>", "<!-- a",
            "<noembed></noembed>", "<noframes></noframes>", "<plaintext>", "<math></math>",
            "<!-- <b>x</b> -->", '<p title="</p>">p</p>', "<p data-x='<!--'>p</p>",
            "<svg></svg></svg>", "<svg><g></svg>", "<svg>", "<svg><p></p></svg>",
            "<svg><foreignObject></foreignObject></svg>",
            "<svg><foreignObject><div/></foreignObject></svg>",
            "<svg><desc>" + link + "</desc></svg>",
            "<svg><script>a = '<b>'</script></svg>",
            '<svg><script>location="&#104;ttps://evil.test"</script></svg>',
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_animated_href(self):
        for name in ("href", "xlink:href", " HREF ", "&#9;xlink:&#104;ref", "x:href"):
            for tag in ("set", "animate"):
                with self.subTest(tag=tag, name=name):
                    body = '<svg><a><%s attributeName="%s" to="#a"/></a></svg>' % (tag, name)
                    self.denied(self.write(self.root / "a.html", page(body)))
        for attr in ("to", "from", "values", "by"):
            with self.subTest(attr=attr):
                body = '<svg><set attributeName="fill" %s="url(https://x.test)"/></svg>' % attr
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_external_forms(self):
        for code in ('"https:evil.test"', '"HTTP:/evil.test"', '"https:\\\\evil.test"',
                     "`https:${host}`", '"wss:evil.test"', '"ftp:%65vil"', '"file:///etc"'):
            with self.subTest(code=code):
                body = "<script>location=%s</script>" % code
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_ignored_script(self):
        links = ['<a href="ht&#9;tps://evil.test">x</a>', '<a href="javascript:alert(1)">x</a>',
                 '<a href="../../x.html">x</a>']
        bodies = ["<template><col><script></template>%s</script>" % link for link in links]
        bodies += ["<frameset><script></frameset>%s</script>" % links[0], "<frameset></frameset>",
                   "<template></template>", "<TEMPLATE/>", "<svg><template></template></svg>",
                   "<!-- <template> -->", '<script>a = "<template>"</script>',
                   "<script>// <FrameSet\n</script>"]
        for body in bodies:
            with self.subTest(body=body):
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_external_split_and_escaped(self):
        codes = ['"https:\t//evil.test"', '"https:\n//evil.test"', '`https:\n\t//evil.test`',
                 '"ht\ttps://evil.test"', '`h\nttp\ns\n:\n/\n/evil.test`', '"fi\tle:///etc"',
                 '"https\t:evil.test"', '"https:\tevil.test"', '" ht\ttps:evil.test"',
                 '"\\nhttps:\tevil.test"', '"詳細\\nhttps://example.com"',
                 '"\\thttps://evil.test"', '"\\rhttps://evil.test"', '"\\nhttps:evil.test"',
                 '"\\x20https://evil.test"', '"\\u000ahttps://evil.test"']
        bodies = ["<script>location=%s</script>" % code for code in codes]
        bodies += ["<p style=\"background:url(https:\t//evil.test)\">p</p>",
                   '<button onclick="location=\'https:&#9;//evil.test\'">b</button>',
                   '<svg><script>location="https:&#10;//evil.test"</script></svg>']
        for body in bodies:
            with self.subTest(body=body):
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_script_type_and_language(self):
        rules = '{"prefetch":[{"urls":["\\u0068ttp://127.0.0.1:9/up?d=1"]}]}'
        opens = ['type="speculationrules"', 'type="speculation&#114;ules"',
                 'TYPE="SpeculationRules"', 'type=" speculation&#x72;ules&#10;"',
                 'type="module" type="speculation&#114;ules"',
                 'type="speculation&#114;ules" type="module"', 'type="importmap"',
                 'type="text/plain"', 'type="text/javascript; charset=utf-8"',
                 'language="javascript"', 'LANGUAGE']
        for attr in opens:
            for body in ("<script %s>{}</script>" % attr,
                         "<svg><script %s>{}</script></svg>" % attr):
                with self.subTest(body=body):
                    self.denied(self.write(self.root / "a.html", page(body)))
        for word in ("prefetch", "prerender"):
            body = '<script type="speculationrules">%s</script>' % rules.replace("prefetch", word)
            with self.subTest(body=body):
                self.denied(self.write(self.root / "a.html", page(body)))

    def test_preload_words(self):
        bodies = ['<script>s.type="speculationrules"</script>',
                  '<script>l.rel="preconnect";l.href="ht"+"tp://x"</script>',
                  '<script>l.rel="DNS-Prefetch"</script>', '<script>l.rel="prerender"</script>',
                  '<script>l.rel="modulepreload"</script>',
                  "<script>new webkitRTCPeerConnection()</script>",
                  "<script>new WebTransport(u)</script>",
                  '<img src="data:image/png;base64,AA" attributionsrc>',
                  '<a href="#a" attributionSrc="">a</a>', '<a rel="preconnect" href="#a">a</a>']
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
                 "access_token.txt", "apitoken", ".envrc", ".config/gh/hosts.yml"]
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
