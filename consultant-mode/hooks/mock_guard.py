"""consultant-mockup エージェント専用の PreToolUse フック。許可したもの以外は exit 2 で拒否する。"""
import json
import os
import re
import stat
import sys
import unicodedata
from html.parser import HTMLParser

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "img-src data:; form-action 'none'; base-uri 'none'")
WS = r"[ \t\n]*"
HEADER = re.compile(
    r"<!DOCTYPE html>" + WS + r'(?:<html(?: lang="ja")?>' + WS + r")?<head>" + WS
    + r'(?:<meta charset="utf-8">' + WS + r")?"
    + r'<meta http-equiv="Content-Security-Policy" content="' + re.escape(CSP) + r'">')
BAD_TAGS = ("base", "iframe", "frame", "object", "embed", "applet", "portal", "link")
BAD_TAG_START = re.compile(r"<(?:" + "|".join(BAD_TAGS) + r")(?![a-z0-9-])")
BAD_STRINGS = ("srcdoc", "<![", "<!-->", "<!--->", "--!>", "rtcpeerconnection")
BAD_END_TAG = re.compile(r"</(?:\s+(?:script|style)|(?:script|style)(?!>))")
URL_ATTRS = {"src", "href", "xlink:href", "action", "formaction", "srcset", "poster",
             "data", "background", "ping", "manifest"}
NAMESPACES = re.compile(
    r"http://www\.w3\.org/(?:2000/svg|1999/xlink|1999/xhtml|1998/math/mathml)"
    r"(?![\w./?#:@%&=-])")
EXTERNAL = re.compile(r"(?<![a-z0-9_-])(?:https?|wss?|ftp|file):|@import")
RAW_TAGS = ("script", "style", "textarea", "title")

SECRET_DIRS = {".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure", ".gcloud", ".git",
               ".password-store", "keychains", "secrets", ".secrets", "credentials"}
SECRET_FILES = {".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", ".htpasswd",
                "settings.local.json", ".claude.json"}
SECRET_PREFIXES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".kdbx",
                   ".tfstate", ".tfvars")
SECRET_WORDS = re.compile(r"secret|credential|password|passwd|service[-_]account"
                          r"|^\.?tokens?$|(?:access|auth|api|refresh)[-_]?tokens?")
DATA_EXTS = {"", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".txt",
             ".properties", ".xml", ".csv"}


class Deny(Exception):
    pass


def check_path(path):
    if not isinstance(path, str) or not os.path.isabs(path):
        raise Deny("file_path は絶対パスの文字列で指定してください")
    if path != path.strip() or any(unicodedata.category(c) in ("Cc", "Cs") or c == "\ufeff"
                                   for c in path):
        raise Deny("パスに制御文字や前後の空白は使えません")


def inside(path, folder):
    """path の祖先（path 自身は除く）に folder と同じ実体があるか。"""
    current = os.path.dirname(path)
    while True:
        if os.path.exists(current) and os.path.samefile(current, folder):
            return True
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def secret_name(path):
    parts = [unicodedata.normalize("NFKC", p).casefold() for p in path.split("/") if p]
    if not parts:
        return False
    name = parts[-1]
    stem, ext = os.path.splitext(name)
    env = name == ".env" or (name.startswith(".env.")
                             and not name.endswith((".example", ".sample", ".template")))
    return bool(SECRET_DIRS.intersection(parts) or env or name in SECRET_FILES
                or name.startswith(SECRET_PREFIXES) or name.endswith(SECRET_SUFFIXES)
                or (ext in DATA_EXTS and SECRET_WORDS.search(stem)))


def check_read(path, claude, root):
    check_path(path)
    normal = os.path.normpath(path)
    for real in (os.path.realpath(path), os.path.realpath(normal)):
        if secret_name(path) or secret_name(normal) or secret_name(real):
            raise Deny("秘密情報を含み得るファイルは読めません")
        if os.path.exists(real) and not os.path.isfile(real):
            raise Deny("通常のファイルだけを読めます")
        if os.path.isdir(claude) and (inside(real, claude) or
                                      (os.path.exists(real) and os.path.samefile(real, claude))):
            if not (os.path.isdir(root) and inside(real, root)):
                raise Deny("~/.claude の中は mockups 以外読めません")


def check_target(path, claude, root):
    check_path(path)
    if ".." in path.split("/"):
        raise Deny("パスに .. は使えません")
    for folder in (claude, root):
        if os.path.islink(folder) or not os.path.isdir(folder):
            raise Deny("~/.claude/mockups が実在のフォルダではありません。作成を依頼してください")
    real = os.path.realpath(path)
    if not inside(real, root):
        raise Deny("書き込めるのは ~/.claude/mockups/ の中だけです")
    if not (path.endswith(".html") and real.endswith(".html")):
        raise Deny("書き込めるのは .html ファイルだけです")
    if os.path.lexists(path):
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Deny("リンク・ハードリンク・フォルダには書き込めません")


def check_external(text):
    if EXTERNAL.search(NAMESPACES.sub("", text.lower())):
        raise Deny("script・style・イベント属性に外部 URL や @import は書けません")


class Checker(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.raw = None
        self.buffer = []
        self.foreign = 0

    def handle_starttag(self, tag, attrs):
        if tag in BAD_TAGS:
            raise Deny("<%s> は使えません" % tag)
        for name, value in attrs:
            value = (value or "").strip()
            if name in URL_ATTRS and value and not value.startswith("#"):
                image = (tag in ("img", "source", "input", "image")
                         and name in ("src", "href", "xlink:href")
                         and value.lower().startswith("data:image/"))
                if not image:
                    raise Deny("%s は #… か画像の data:image/ だけです" % name)
            if name.startswith("on") or name == "style":
                check_external(value)
        if tag in ("svg", "math"):
            self.foreign += 1
        if tag in RAW_TAGS and self.raw is None:
            self.raw, self.buffer = tag, []

    def handle_startendtag(self, tag, attrs):
        if tag in RAW_TAGS:
            raise Deny("<%s/> の省略形は使えません" % tag)
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in ("svg", "math") and self.foreign:
            self.foreign -= 1
        if tag != self.raw:
            return
        text = "".join(self.buffer)
        if tag in ("script", "style"):
            check_external(text)
            if tag == "script" and "<!--" in text:
                raise Deny("script の中に <!-- は書けません")
            if self.foreign and re.search(r"<[a-zA-Z!]", text):
                raise Deny("SVG・MathML 内の script・style にタグは書けません")
        self.raw = None

    def handle_data(self, data):
        if self.raw:
            self.buffer.append(data)
        if (self.raw is None or self.foreign) and self.raw not in ("script", "style"):
            if re.search(r"<[a-zA-Z]", data):
                raise Deny("壊れたタグがあります。文字の < は &lt; と書いてください")


def check_html(text):
    if "\r" in text or "\x00" in text:
        raise Deny("CR と NUL は使えません。改行は LF にしてください")
    if not HEADER.match(text):
        raise Deny("先頭は指定の固定形（DOCTYPE・head・CSP の meta）にしてください")
    lower = text.lower()
    if lower.count("http-equiv") > 1 or BAD_TAG_START.search(lower) or BAD_END_TAG.search(lower):
        raise Deny("追加の http-equiv、禁止タグ、不正な終了タグは使えません")
    for word in BAD_STRINGS:
        if word in lower:
            raise Deny("%s は使えません" % word)
    parser = Checker()
    parser.feed(text)
    parser.close()
    if parser.raw in ("script", "style"):
        raise Deny("script・style が閉じていません")


def edited_texts(path, data):
    """Edit 適用後の全文の候補を返す。"""
    old, new = data["old_string"], data["new_string"]
    with open(path, "rb") as handle:
        current = handle.read().decode("utf-8")
    if "\r" in current + old + new:
        raise Deny("CR を含む内容は編集できません")
    every = data.get("replace_all", False)
    count = current.count(old) if old else 0
    if count == 0 or (count > 1 and not every):
        raise Deny("old_string が空、不一致、または複数一致です")
    limit = -1 if every else 1
    results = [current.replace(old, new, limit)]
    # 削除のとき、直後の改行も一緒に消される場合があるので両方を検査する
    if not new and not old.endswith("\n") and old + "\n" in current:
        results.append(current.replace(old + "\n", new, limit))
    return results


def run():
    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    tool = event.get("tool_name")
    if tool == "SubagentHandback":
        return
    if tool not in ("Read", "Write", "Edit"):
        raise Deny("このエージェントが使えるのは Read・Write・Edit だけです")
    data = event["tool_input"]
    home = os.path.expanduser("~")
    if not os.path.isabs(home):
        raise Deny("HOME が絶対パスではありません")
    claude = os.path.join(home, ".claude")
    root = os.path.join(claude, "mockups")
    if tool == "Read":
        check_read(data["file_path"], claude, root)
        return
    required = {"file_path", "content"} if tool == "Write" else {"file_path", "old_string",
                                                                "new_string"}
    optional = set() if tool == "Write" else {"replace_all"}
    if not (required <= set(data) <= required | optional):
        raise Deny("入力のキーが不足しているか、未知のキーがあります")
    if not all(isinstance(data[key], str) for key in required):
        raise Deny("入力の型が不正です")
    if not isinstance(data.get("replace_all", False), bool):
        raise Deny("replace_all は真偽値にしてください")
    path = data["file_path"]
    check_target(path, claude, root)
    for text in [data["content"]] if tool == "Write" else edited_texts(path, data):
        text.encode("utf-8")
        check_html(text)


def report(message):
    sys.stderr.buffer.write(("[mock-guard] " + message + "\n").encode("utf-8", "replace"))


def main():
    try:
        run()
        return 0
    except Deny as error:
        report(str(error))
    except BaseException as error:
        report("検査できないため拒否しました（%s）。入力を確認してください" % type(error).__name__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
