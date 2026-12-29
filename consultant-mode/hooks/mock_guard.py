"""consultant-mockup エージェント専用の PreToolUse フック。許可したもの以外は exit 2 で拒否する。"""
import html
import json
import os
import re
import stat
import sys
import unicodedata

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "img-src data:; form-action 'none'; base-uri 'none'")
WS = r"[ \t\n]*"
HEADER = re.compile(
    r"<!DOCTYPE html>" + WS + r'(?:<html(?: lang="ja")?>' + WS + r")?<head>" + WS
    + r'(?:<meta charset="utf-8">' + WS + r")?"
    + r'<meta http-equiv="Content-Security-Policy" content="' + re.escape(CSP) + r'">')
# template・frameset の中ではブラウザが <script> を無視することがあり、中身の解釈がずれる
BAD_TAGS = ("base", "iframe", "frame", "object", "embed", "applet", "portal", "link",
            "noscript", "xmp", "noembed", "noframes", "plaintext", "template", "frameset")
BAD_TAG_START = re.compile(r"<(?:" + "|".join(BAD_TAGS) + r")(?![a-z0-9-])")
# 先読み・事前接続・WebRTC などは CSP で止まらないため、関連語ごと拒否する
BAD_STRINGS = ("srcdoc", "<![", "<!-->", "<!--->", "--!>", "rtcpeerconnection", "webtransport",
               "speculationrules", "prefetch", "prerender", "preconnect", "modulepreload",
               "attributionsrc")
# speculationrules など、実行以外の働きをする type を通さないための許可リスト
SCRIPT_TYPES = ("", "text/javascript", "application/javascript", "module", "application/json")
BAD_END_TAG = re.compile(r"</(?:\s+(?:script|style)|(?:script|style)(?!>))")
URL_ATTRS = {"src", "href", "xlink:href", "action", "formaction", "srcset", "poster",
             "data", "background", "ping", "manifest"}
NAMESPACES = re.compile(
    r"http://www\.w3\.org/(?:2000/svg|1999/xlink|1999/xhtml|1998/math/mathml)"
    r"(?![\w./?#:@%&=-])")
# https:evil.test のようなスラッシュ無しも URL になる。{file: "a"} や "https:" だけの文字列は許可する
# URL の解析ではタブ・改行が取り除かれるので、スキーム名やコロンの前後に挟まっていても拾う
GAP = r"[\t\n]*"
WEB = "|".join(GAP.join(name) for name in ("https", "http", "wss", "ws", "ftp"))
# 語の途中（profile: など）は除く。ただし JS の "\n" などのエスケープ直後は対象
LEAD = (r"(?:(?<![a-z0-9_-])|(?<=\\[ntrfvb])"
        r"|(?<=\\x[0-9a-f]{2})|(?<=\\u[0-9a-f]{4}))")
NOT_URL = r"""(?![\s"'`,;)}\]]|$)"""
EXTERNAL = re.compile(
    LEAD + "(?:" + WEB + "|" + GAP.join("file") + ")" + GAP + ":" + GAP + r"[\\/]"
    + "|" + LEAD + r"(?:https?|wss?|ftp):" + NOT_URL
    # スラッシュ無しでタブ・改行を挟む形は、普通のオブジェクトと区別するため文字列の先頭だけ
    + "|" + r"""(?:["'`(]|\\[ntr])[ \t\n]*(?:""" + WEB + ")" + GAP + ":" + GAP + NOT_URL
    + "|@import")
# HTML はパーサーの解釈に頼らず、ブラウザと同じに読める厳格な構文だけを許可する
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
RISKY = re.compile(r"<[a-zA-Z/!?]")  # ブラウザがタグやコメントとして読み得る <
ATTR = (r"[ \t\n]+([A-Za-z_:@][A-Za-z0-9_:.-]*)"
        r"""(?:[ \t\n]*=[ \t\n]*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))(?![^ \t\n/>]))?""")
ATTRS = re.compile(ATTR)
TAG = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)((?:" + ATTR + r")*)[ \t\n]*(/?)>")
SCRIPT_END = re.compile(r"</script(?=[ \t\n/>])", re.I | re.A)
RAW_TAGS = ("script", "style", "textarea", "title")
# svg の中で使える要素。HTML の解釈に切り替わる要素（foreignObject、div など）は含めない
SVG_TAGS = re.compile(
    r"svg|g|defs|symbol|use|path|rect|circle|ellipse|line|polyline|polygon|text|tspan|textpath"
    r"|marker|lineargradient|radialgradient|stop|clippath|mask|pattern|filter|fe[a-z]+|title|desc"
    r"|metadata|style|script|a|image|switch|view|set|animate|animatetransform|animatemotion|mpath")

SECRET_DIRS = {".ssh", ".aws", ".gnupg", ".kube", ".docker", ".azure", ".gcloud", ".git",
               ".password-store", "keychains", "secrets", ".secrets", "credentials"}
SECRET_FILES = {".netrc", ".npmrc", ".pypirc", ".pgpass", ".git-credentials", ".htpasswd",
                "settings.local.json", ".claude.json", ".envrc"}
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
    gh = (".config", "gh") in zip(parts, parts[1:])
    return bool(SECRET_DIRS.intersection(parts) or gh or env or name in SECRET_FILES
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


def check_tag(tag, attrs):
    if tag in BAD_TAGS or tag == "math":
        raise Deny("<%s> は使えません" % tag)
    for found in ATTRS.finditer(attrs):
        name = found.group(1).lower()
        source = found.group(2) or found.group(3) or found.group(4) or ""
        if RISKY.search(source):
            raise Deny("属性値の中のタグは書けません。< は &lt; と書いてください")
        value = html.unescape(source).strip(" \t\n\r\f")
        if tag == "script":  # 属性が重複しても全部を検査する
            if name == "language":
                raise Deny("script の language 属性は使えません")
            if name == "type" and value.lower() not in SCRIPT_TYPES:
                raise Deny("script の type は省略か JavaScript・module・application/json だけです")
        if name in URL_ATTRS and value and not value.startswith("#"):
            image = (tag in ("img", "source", "input", "image")
                     and name in ("src", "href", "xlink:href")
                     and value.lower().startswith("data:image/"))
            if not image:
                raise Deny("%s は #… か画像の data:image/ だけです" % name)
        if name == "attributename" and value.strip().lower().split(":")[-1].strip() == "href":
            raise Deny("アニメーションで href は変更できません")
        if name.startswith("on") or name in ("style", "to", "from", "values", "by"):
            check_external(value)


def check_raw(text, pos, tag, in_svg):
    """script などの中身を検査し、終了タグの直後の位置を返す。"""
    # HTML の script だけは中身にタグを書ける。ほかは最初に現れるタグが自分の終了タグであること
    pattern = SCRIPT_END if tag == "script" and not in_svg else RISKY
    found = pattern.search(text, pos)
    closing = "</%s>" % tag
    if not found or text[found.start():found.start() + len(closing)].lower() != closing:
        raise Deny("<%s> が閉じていないか、中にタグがあります" % tag)
    content = text[pos:found.start()]
    if tag in ("script", "style"):
        check_external(content)
        check_external(html.unescape(content))  # svg の中では文字参照が解釈される
        if tag == "script" and "<!--" in content:
            raise Deny("script の中に <!-- は書けません")
    return found.start() + len(closing)


def check_markup(text, pos):
    stack = []  # 開いている svg とその中の要素
    while True:
        found = RISKY.search(text, pos)
        if not found:
            break
        start = found.start()
        if text.startswith("<!--", start):
            end = text.find("-->", start + 4)
            if end < 0 or RISKY.search(text, start + 4, end):
                raise Deny("コメントが閉じていないか、中にタグがあります")
            pos = end + 3
            continue
        match = TAG.match(text, start)
        if not match:
            raise Deny("壊れたタグがあります。属性は半角空白で区切り、文字の < は &lt; と書いてください")
        closing, tag, attrs = match.group(1, 2, 3)
        empty = match.group(TAG.groups)  # 末尾の /
        tag, pos = tag.lower(), match.end()
        if closing:
            bad = stack.pop() != tag if stack else tag in ("svg", "math")
            if attrs or empty or bad:
                raise Deny("終了タグが不正か、svg の中で対応が取れていません")
            continue
        check_tag(tag, attrs)
        if stack and not SVG_TAGS.fullmatch(tag):
            raise Deny("svg の中で <%s> は使えません" % tag)
        in_svg = bool(stack) or tag == "svg"
        if tag in RAW_TAGS or (tag == "desc" and in_svg):
            if empty:
                raise Deny("<%s/> の省略形は使えません" % tag)
            pos = check_raw(text, pos, tag, in_svg)
        elif in_svg and not empty:
            stack.append(tag)
    if stack:
        raise Deny("svg が閉じていません")


def check_html(text):
    if CONTROL.search(text):
        raise Deny("CR・NUL などの制御文字は使えません。改行は LF にしてください")
    header = HEADER.match(text)
    if not header:
        raise Deny("先頭は指定の固定形（DOCTYPE・head・CSP の meta）にしてください")
    lower = text.lower()
    if lower.count("http-equiv") > 1 or BAD_TAG_START.search(lower) or BAD_END_TAG.search(lower):
        raise Deny("追加の http-equiv、禁止タグ、不正な終了タグは使えません")
    for word in BAD_STRINGS:
        if word in lower:
            raise Deny("%s は使えません" % word)
    check_markup(text, header.end())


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
