#!/usr/bin/env python3
"""整理の前に控えを取り、失敗した項目だけを戻す。start → 編集 → record → テスト → restore / cleanup。

方針はデータを失わないこと。restore は検査を全件終えるまで何も書き換えず、何も消さない。
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata

MARKER = ".refactor-guide-backup"
MANIFEST = "manifest.json"
EXCLUDED = {"node_modules", ".git", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}


class Abort(Exception):
    pass


def show(rel):
    return rel if rel.isprintable() else repr(rel)


def listing(title, rels):
    return "\n".join([title] + ["  " + show(r) for r in sorted(rels)])


def fold(name):
    """大文字小文字・濁点の表し方を区別しないファイルシステムで、同じ名前になるかの比較用。"""
    return unicodedata.normalize("NFC", name).casefold()


def full(repo, rel):
    return os.path.join(repo, *rel.split("/"))


def prefixes(rel):
    parts = rel.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


def check_rel(raw):
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if os.path.isabs(raw) or not parts or ".." in parts or ".git" in map(fold, parts):
        raise Abort("扱えないパスです（絶対パス・..・.git は不可）: " + show(raw))
    return "/".join(parts)


def scan(repo, excluded=frozenset([".git"])):
    """(ファイルとリンクの集合, フォルダの集合)。名前はディスク上のまま。リンクはたどらない。"""
    def fail(error):
        raise Abort("読めないフォルダがあります: {}".format(error))

    files, dirs = set(), set()
    for base, subdirs, names in os.walk(repo, onerror=fail):
        prefix = "" if base == repo else os.path.relpath(base, repo).replace(os.sep, "/") + "/"
        links = [d for d in subdirs if os.path.islink(os.path.join(base, d))]
        subdirs[:] = [d for d in subdirs if d not in links and d not in excluded]
        dirs.update(prefix + d for d in subdirs)
        files.update(prefix + n for n in names + links if n != ".git")
    return files, dirs


def on_disk(rel, tree):
    """指定の名前に当たる、ディスク上の名前。1つに決まらなければ中止する。"""
    found = [r for r in tree[0] | tree[1] if fold(r) == fold(rel)]
    if len(found) != 1:
        raise Abort("ディスク上の名前と対応づけられません。正しい名前を指定してください: " + show(rel))
    return found[0]


def nested_repos(repo, tree):
    """サブモジュールと、入れ子の Git リポジトリのフォルダ。"""
    return sorted(d for d in tree[1] if os.path.lexists(os.path.join(full(repo, d), ".git")))


def state(repo, rel, tree):
    """いまの種別・権限・内容。大文字小文字まで同じ名前がなければ None（存在しない）。"""
    files, dirs = tree
    if rel in dirs:
        return {"type": "dir"}
    if rel not in files:
        return None
    p = full(repo, rel)
    st = os.lstat(p)
    if stat.S_ISLNK(st.st_mode):
        return {"type": "link", "to": os.readlink(p)}
    if not stat.S_ISREG(st.st_mode):
        return {"type": "other"}
    return {"type": "file", "mode": stat.S_IMODE(st.st_mode), "sha": sha256(p)}


def sha256(p):
    digest = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def linked_parents(repo, rels):
    """親フォルダのうち、リンクになっているもの。"""
    return {p for rel in rels for p in prefixes(rel)[:-1] if os.path.islink(full(repo, p))}


def is_inside(child, parent):
    return os.path.commonpath([os.path.realpath(child), os.path.realpath(parent)]) == os.path.realpath(parent)


def save(bk, manifest):
    tmp = os.path.join(bk, MANIFEST + ".tmp")
    with open(tmp, "w", encoding="ascii") as f:
        json.dump(manifest, f)
    os.replace(tmp, os.path.join(bk, MANIFEST))


def load(bk):
    if not all(os.path.isfile(os.path.join(bk, n)) for n in (MARKER, MANIFEST)):
        raise Abort("控え場所ではありません（目印か manifest がありません）: " + show(bk))
    with open(os.path.join(bk, MANIFEST), encoding="ascii") as f:
        manifest = json.load(f)
    repo = manifest["repo"]
    if not os.path.isdir(repo) or os.path.realpath(repo) != repo:
        raise Abort("控えを取った対象フォルダがありません: " + show(repo))
    for rel in list(manifest["targets"]) + list((manifest["record"] or {}).get("changed", {})):
        check_rel(rel)
    return manifest


def git_files(repo):
    """Git の追跡中と、無視されない未追跡。Git 管理外なら None。"""
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    try:
        r = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           capture_output=True, env=env)
    except FileNotFoundError:
        return None
    return [os.fsdecode(n) for n in r.stdout.split(b"\0") if n] if r.returncode == 0 else None


def start(repo, names):
    """names が None なら範囲全体。控え場所のパスを返す。"""
    repo = os.path.realpath(repo)
    if not os.path.isdir(repo):
        raise Abort("対象フォルダがありません: " + show(repo))
    tree = scan(repo)
    whole = names is None
    if whole:
        names = git_files(repo)
        if names is None:
            names = scan(repo, EXCLUDED)[0]
    listed = [check_rel(name.rstrip("/") if whole else name) for name in names]
    explicit, rels = set(listed), set()
    for rel in listed:
        # 存在するのに同じ名前がない（大文字小文字や濁点の表し方の違い）。
        # ディスク上の名前も列挙されていれば改名先なので、そのまま扱う
        if (rel not in tree[0] and rel not in tree[1] and os.path.lexists(full(repo, rel))
                and not linked_parents(repo, [rel])):
            found = on_disk(rel, tree)
            if found not in explicit:
                if not whole:
                    print("ディスク上の名前に直しました: {} → {}".format(show(rel), show(found)), file=sys.stderr)
                rel = found
        if rel in tree[1]:
            if whole:
                continue  # サブモジュールや入れ子のリポジトリ
            raise Abort("フォルダは指定できません。中のファイルを列挙してください: " + show(rel))
        rels.add(rel)
    if linked_parents(repo, rels):
        raise Abort(listing("親フォルダがリンクのファイルは扱えません。実体のパスを指定してください:",
                            linked_parents(repo, rels)))
    if not rels:
        raise Abort("控える対象がありません")

    bk = os.path.realpath(tempfile.mkdtemp(prefix="refactor-guide."))
    try:
        if is_inside(bk, repo):
            raise Abort("控え場所が対象フォルダの中になります。TMPDIR を確かめてください")
        open(os.path.join(bk, MARKER), "w").close()
        os.mkdir(os.path.join(bk, "files"))
        targets = {}
        nested = nested_repos(repo, tree)
        skipped = [d for d in nested if whole and any(f.startswith(d + "/") and f not in rels for f in tree[0])]
        for number, rel in enumerate(sorted(rels)):
            before = state(repo, rel, tree)
            if before and before["type"] == "other":
                raise Abort("通常のファイルでもリンクでもありません: " + show(rel))
            if before and before["type"] == "file":
                before["copy"] = str(number)
                shutil.copyfile(full(repo, rel), os.path.join(bk, "files", before["copy"]))
                if sha256(os.path.join(bk, "files", before["copy"])) != before["sha"]:
                    raise Abort("控えている間に内容が変わりました: " + show(rel))
            targets[rel] = before
        save(bk, {"repo": repo, "whole": whole, "targets": targets, "files": sorted(tree[0]),
                  "dirs": sorted(tree[1]), "nested": nested, "skipped": skipped, "record": None})
    except BaseException:
        shutil.rmtree(bk, ignore_errors=True)
        raise
    if skipped:
        print(listing("警告: 次のフォルダは別の Git リポジトリのため、中を控えていません"
                      "（中を直すなら、--repo にそのフォルダを指定して別に控えます）:", skipped), file=sys.stderr)
    missing = [r for r in rels if targets[r] is None]
    if missing and not whole:
        print(listing("まだ無いファイル（新規作成の予定。名前の打ち間違いでないか確かめてください）:", missing),
              file=sys.stderr)
    return bk


def original(manifest, rel):
    before = manifest["targets"].get(rel)
    return {k: v for k, v in before.items() if k != "copy"} if before else None


def current(manifest, rel, tree):
    """state と同じ。ただし、控え時点に無かった名前がフォルダになっていれば「無い」とみなす。

    記録でファイルがあった位置が後からフォルダになった場合は、記録後の変更として扱う。
    """
    now = state(manifest["repo"], rel, tree)
    if now == {"type": "dir"} and original(manifest, rel) is None:
        recorded = (manifest["record"] or {}).get("changed", {}).get(rel)
        if rel in manifest["dirs"] or recorded is None:
            return None
    return now


def record(bk):
    manifest = load(bk)
    if manifest["record"] is not None:
        raise Abort("記録済みです。後からの編集を取り込まないため、記録し直せません")
    repo, targets, tree = manifest["repo"], manifest["targets"], scan(manifest["repo"])
    new = tree[0] - set(manifest["files"])
    unlisted = set()
    if not manifest["whole"]:
        # 列挙していない新規ファイルは消さない。大文字小文字だけの改名先は列挙したものとみなす
        listed = {fold(r) for r in targets}
        unlisted = {r for r in new if fold(r) not in listed}
    folders, inside = set(), set()
    if manifest["whole"]:
        # 中を控えていないリポジトリは、新規ファイルも消さない（控え後に現れたものを含む）
        folders = set(manifest["skipped"]) | (set(nested_repos(repo, tree)) - set(manifest["nested"]))
        inside = {r for r in new if folders & set(prefixes(r)[:-1])}
    changed = {r: current(manifest, r, tree) for r in set(targets) | (new - unlisted - inside)}
    changed = {r: now for r, now in changed.items() if now != original(manifest, r)}
    lost = set(manifest["files"]) - tree[0] - set(targets)
    manifest["record"] = {"changed": changed, "lost": sorted(lost), "unlisted": sorted(unlisted),
                          "skipped": sorted(folders)}
    save(bk, manifest)
    for rel, now in sorted(changed.items()):
        kind = "新規" if original(manifest, rel) is None else "削除" if now is None else "変更"
        print(kind + ": " + show(rel))
    if not changed:
        print("控えた対象に変更はありません")
    if unlisted:
        print(listing("列挙していない新規ファイル（restore では消しません）:", unlisted))
    if folders:
        print(listing("別の Git リポジトリ（中は記録も復元もしません）:", folders))
    if lost:
        print(listing("警告: 控えていないファイルが消えたか移動しました。手で戻すまで restore できません:", lost))


def plan_restore(bk, manifest):
    """何も変更せずに全件を検査し、(消すもの, 書き戻すもの, 先に空にするフォルダ) を返す。"""
    repo, rec = manifest["repo"], manifest["record"]
    if rec is None:
        raise Abort("record がまだです")
    problems = []

    def report(title, rels):
        if rels:
            problems.append(listing(title, rels))

    def broken(before):
        p = os.path.join(bk, "files", before["copy"])
        return os.path.islink(p) or not os.path.isfile(p) or sha256(p) != before["sha"]

    report("控えが欠けているか壊れています:",
           [r for r, b in manifest["targets"].items() if b and b["type"] == "file" and broken(b)])
    # 控えた時と同じリンクに戻っている親は、途中で失敗した復元が戻したものなので除く。
    # その下の親も、戻したリンクの先の中身（scan はたどらない）なので除く
    linked = linked_parents(repo, rec["changed"])
    restored = {p for p in linked if original(manifest, p) == {"type": "link", "to": os.readlink(full(repo, p))}}
    # 控え時にファイルかリンクだが対象外だった位置は、下に書き戻すものがない（手で戻したリンクを通す）
    restored |= {p for p in linked if p in manifest["files"] and p not in manifest["targets"]}
    report("親フォルダがリンクに置き換わっています:", {p for p in linked if not restored & set(prefixes(p))})
    if problems:
        raise Abort("\n".join(problems))

    tree = files, dirs = scan(repo)
    report("控えていないファイルが消えたままです。先に手で戻してください:", set(rec["lost"]) - files)
    delete, write, differs = [], [], []
    for rel, after in rec["changed"].items():
        now, before = current(manifest, rel, tree), original(manifest, rel)
        if now == before:
            continue
        # フォルダを消した直後に中断した場合は now が None になる
        if now != after and not (now is None and after == {"type": "dir"}):
            differs.append(rel)
        elif before is None:
            delete.append(rel)
        else:
            write.append(rel)
    report("記録した後に変わっています:", differs)

    def removable(folder):
        # scan は .git を数えないが、あるとフォルダを消せない
        if any(".git" in subdirs + names for _, subdirs, names in os.walk(full(repo, folder))):
            return False
        return all(f in delete for f in files if f.startswith(folder + "/"))

    clear, blocked = set(), []
    for rel in write:
        for p in prefixes(rel):
            if p in files:
                if p != rel and p not in delete:
                    blocked.append(p)
            elif p in dirs:
                if p == rel:
                    clear.add(p)
                    if not removable(p):
                        blocked.append(p)
                continue
            elif os.path.lexists(full(repo, p)):  # 大文字小文字などが違う名前が場所を塞いでいる
                parent = os.path.dirname(p)
                for name in os.listdir(full(repo, parent) if parent else repo):
                    other = parent + "/" + name if parent else name
                    if fold(other) != fold(p):
                        continue
                    if other in dirs:
                        clear.add(other)
                        if other in manifest["dirs"] or not removable(other):
                            blocked.append(other)
                    elif other not in delete:
                        blocked.append(other)
            break
    report("戻す位置に、消せないファイルやフォルダがあります（空でない、または名前だけが違う）:", set(blocked))
    if problems:
        raise Abort("\n".join(problems))
    return delete, write, clear


def put_back(bk, repo, rel, before):
    target = full(repo, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".refactor-guide-", dir=os.path.dirname(target)) as work:
        tmp = os.path.join(work, "new")
        if before["type"] == "link":
            os.symlink(before["to"], tmp)
        else:
            shutil.copyfile(os.path.join(bk, "files", before["copy"]), tmp)
            os.chmod(tmp, before["mode"])
        os.replace(tmp, target)


def restore(bk):
    manifest = load(bk)
    repo = manifest["repo"]
    delete, write, clear = plan_restore(bk, manifest)
    if delete or write:
        os.makedirs(os.path.join(bk, "discarded"), exist_ok=True)
        discarded = tempfile.mkdtemp(dir=os.path.join(bk, "discarded"))
        present = scan(repo)[0]
        # 上書きや削除の前に、いまの内容を残す。実在する名前だけにして、改名の前後が重ならないようにする
        for rel in (r for r in delete + write if r in present):
            os.makedirs(os.path.dirname(full(discarded, rel)), exist_ok=True)
            shutil.copy2(full(repo, rel), full(discarded, rel), follow_symlinks=False)
    if os.path.isdir(os.path.join(bk, "discarded")):
        print("戻す前の内容の退避先（cleanup すると消えます）: " + show(os.path.join(bk, "discarded")))
    for rel in delete:
        os.remove(full(repo, rel))
        print("削除: " + show(rel))
        for folder in reversed(prefixes(rel)[:-1]):
            if folder in manifest["dirs"] or os.listdir(full(repo, folder)):
                break
            os.rmdir(full(repo, folder))
    for folder in clear:
        if os.path.isdir(full(repo, folder)):
            for base, _, _ in os.walk(full(repo, folder), topdown=False):
                os.rmdir(base)
    for rel in write:
        put_back(bk, repo, rel, manifest["targets"][rel])
        print("書き戻し: " + show(rel))

    tree = scan(repo)
    wrong = [r for r in manifest["record"]["changed"] if current(manifest, r, tree) != original(manifest, r)]
    if wrong:
        raise Abort(listing("戻した後の照合で不一致があります:", wrong))
    print("戻して照合しました（書き戻し {} 件、削除 {} 件）".format(len(write), len(delete)))
    others = [r for r in manifest["targets"] if current(manifest, r, tree) != original(manifest, r)]
    if others:
        print(listing("記録の後に変わったため、そのままにしたファイル:", others))
    if manifest["record"]["unlisted"]:
        print(listing("列挙していない新規ファイル（消していません）:", manifest["record"]["unlisted"]))
    if manifest["record"]["skipped"]:
        print(listing("注意: 次の別の Git リポジトリの中は戻していません（変更があれば残っています）:",
                      manifest["record"]["skipped"]))


def cleanup(bk):
    repo = load(bk)["repo"]
    if os.path.islink(bk) or is_inside(bk, repo) or is_inside(repo, bk):
        raise Abort("削除できない場所です: " + show(bk))
    shutil.rmtree(bk)


def main():
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.stderr.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="整理の前の控えと復元", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("start", help="控えを取り、控え場所を表示する", allow_abbrev=False)
    p.add_argument("--repo", required=True, help="対象フォルダ")
    p.add_argument("--all", action="store_true", help="範囲全体を控える")
    p.add_argument("--files", nargs=argparse.REMAINDER, help="対象ファイル（最後に書く）")
    for name, text in [("record", "編集で変わったものを記録する"), ("restore", "記録した変更を戻す"),
                       ("cleanup", "控え場所を削除する")]:
        commands.add_parser(name, help=text, allow_abbrev=False).add_argument("--backup", required=True)
    args = parser.parse_args()
    try:
        if args.command == "start":
            if args.all == bool(args.files):
                raise Abort("--all か --files（ファイルを1つ以上）の、どちらか一方を指定してください")
            print(start(args.repo, None if args.all else args.files))
        else:
            {"record": record, "restore": restore, "cleanup": cleanup}[args.command](os.path.abspath(args.backup))
    except (Abort, OSError, ValueError, KeyError) as error:
        print("中止: {}".format(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
