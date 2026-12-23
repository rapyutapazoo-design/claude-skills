"""backup.py の回帰テスト。一時フォルダ（空白・日本語を含む）だけを使う。"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

SCRIPT = str(Path(__file__).resolve().parent.parent / "scripts" / "backup.py")


def snapshot(root):
    """名前・内容・権限・リンク先。フォルダも含み、.git の中は除く。"""
    out = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for n in files + dirs:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, root)
            mode = stat.S_IMODE(os.lstat(p).st_mode)
            if os.path.islink(p):
                out[rel] = ("link", os.readlink(p))
            elif os.path.isdir(p):
                out[rel] = ("dir", mode)
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", f.read(), mode)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="整理 テスト "))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "対象 repo")
        os.makedirs(self.repo)
        empty = os.path.join(self.tmp, "empty.gitconfig")
        open(empty, "w").close()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=self.tmp, TMPDIR=self.tmp, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=empty,
                        GIT_CEILING_DIRECTORIES=self.tmp, PYTHONDONTWRITEBYTECODE="1")

    def run_cmd(self, *args, ok=True, err=False):
        r = subprocess.run([sys.executable, SCRIPT, *args], env=self.env, cwd=self.tmp,
                           capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode == 0, ok, (args, r.stdout, r.stderr))
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout if ok and not err else r.stderr

    def start(self, *files):
        mode = ["--files", *files] if files else ["--all"]
        return self.run_cmd("start", "--repo", self.repo, *mode).strip()

    def record(self, bk):
        return self.run_cmd("record", "--backup", bk)

    def restore(self, bk, ok=True):
        return self.run_cmd("restore", "--backup", bk, ok=ok)

    def refused(self, bk):
        """中止し、対象フォルダが何も変わらないこと。"""
        before = snapshot(self.repo)
        message = self.restore(bk, ok=False)
        self.assertEqual(snapshot(self.repo), before)
        return message

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, *args], env=self.env, check=True,
                       capture_output=True, timeout=30)

    def p(self, rel):
        return os.path.join(self.repo, rel)

    def write(self, rel, text):
        os.makedirs(os.path.dirname(self.p(rel)), exist_ok=True)
        with open(self.p(rel), "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, rel):
        with open(self.p(rel), encoding="utf-8") as f:
            return f.read()


class FullCycleTest(Base):
    NAMES = ["keep.txt", "src/日本語 の 名前.py", "-dash.txt", "改\n行.txt", "del.txt", "ren.txt",
             "to_dir", "to_link", "deep/only/one.txt", "Case.txt", "Folder/inner.txt"]

    def make_tree(self):
        for rel in self.NAMES:
            self.write(rel, "original " + rel)
        self.write("run.sh", "#!/bin/sh\n")
        os.chmod(self.p("run.sh"), 0o755)
        os.symlink("keep.txt", self.p("link"))

    def refactor(self):
        for rel in ["keep.txt", "src/日本語 の 名前.py", "-dash.txt", "改\n行.txt"]:
            self.write(rel, "changed")
        os.chmod(self.p("run.sh"), 0o644)
        os.remove(self.p("del.txt"))
        os.rename(self.p("ren.txt"), self.p("renamed 後.txt"))
        os.remove(self.p("to_dir"))
        self.write("to_dir/a/inner.txt", "new")
        os.remove(self.p("to_link"))
        os.symlink("keep.txt", self.p("to_link"))
        os.remove(self.p("link"))
        os.symlink("run.sh", self.p("link"))
        shutil.rmtree(self.p("deep"))
        self.write("deep", "file now")
        os.rename(self.p("Case.txt"), self.p("case.txt"))
        os.rename(self.p("Folder"), self.p("folder"))
        self.write("-new.txt", "new")

    def cycle(self, bk, before):
        self.refactor()
        self.record(bk)
        self.write("test_output.log", "after record")
        self.restore(bk)
        after = snapshot(self.repo)
        self.assertEqual(after.pop("test_output.log")[1], b"after record")
        self.assertEqual(after, before)
        self.restore(bk)  # 再実行しても安全
        self.run_cmd("cleanup", "--backup", bk)
        self.assertFalse(os.path.exists(bk))

    def test_git_all(self):
        self.git("init", "-q")
        self.make_tree()
        self.write(".gitignore", "secret.env\n")
        self.write("secret.env", "keep me")
        self.git("add", "--", "keep.txt", "-dash.txt", "del.txt", "ren.txt", "link", ".gitignore")
        before = snapshot(self.repo)
        bk = self.start()
        self.assertFalse(bk.startswith(self.repo))
        self.cycle(bk, before)

    def test_non_git_all(self):
        self.make_tree()
        self.write("node_modules/pkg/index.js", "dep")
        before = snapshot(self.repo)
        bk = self.start()
        with open(os.path.join(bk, "manifest.json")) as f:
            self.assertNotIn("node_modules/pkg/index.js", json.load(f)["targets"])
        self.cycle(bk, before)

    def test_files_mode(self):
        self.make_tree()
        before = snapshot(self.repo)
        bk = self.start(*self.NAMES, "run.sh", "link", "renamed 後.txt", "./-new.txt")
        self.write("unlisted.txt", "user")
        self.refactor()
        # フォルダは列挙できないので、フォルダとの置き換えは --all で確かめる
        shutil.rmtree(self.p("to_dir"))
        self.write("to_dir", "changed")
        os.remove(self.p("deep"))
        out = self.record(bk)
        self.assertIn("列挙していない新規ファイル", out)
        self.restore(bk)
        after = snapshot(self.repo)
        self.assertEqual(after.pop("unlisted.txt")[1], b"user")
        self.assertEqual(after, before)

    def test_file_replaced_folder_rerun(self):
        self.write("d/a", "1")
        before = snapshot(self.repo)
        bk = self.start()
        shutil.rmtree(self.p("d"))
        self.write("d", "file")
        self.record(bk)
        self.restore(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_nfd_name(self):
        self.git("init", "-q")
        name = unicodedata.normalize("NFD", "が.txt")
        self.write(name, "1")
        self.git("add", "--", name)
        before = snapshot(self.repo)
        bk = self.start()
        self.write(name, "2")
        self.record(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)


class ReviewRegressionTest(Base):
    def test_untouched_user_edit_survives(self):
        """重大1: 整理で触っていないファイルは巻き戻さない。"""
        self.write("a", "1")
        self.write("user.txt", "1")
        bk = self.start()
        self.write("a", "2")
        self.record(bk)
        self.write("user.txt", "user edit")
        self.restore(bk)
        self.assertEqual((self.read("a"), self.read("user.txt")), ("1", "user edit"))

    def test_edit_after_record_aborts(self):
        """重大1: 戻す対象が記録後に変わっていたら、何も変えない。"""
        self.write("a", "1")
        self.write("b", "1")
        bk = self.start()
        self.write("a", "2")
        self.write("b", "2")
        self.record(bk)
        self.write("b", "user edit")
        self.assertIn("記録した後に変わっています", self.refused(bk))
        self.run_cmd("record", "--backup", bk, ok=False)  # 記録し直してユーザーの編集を取り込まない

    def test_other_folder_is_never_touched(self):
        """重大2: 戻し先は控えに記録され、指定し直せない。"""
        self.write("a", "A")
        other = os.path.join(self.tmp, "別 project")
        os.makedirs(other)
        with open(os.path.join(other, "a"), "w") as f:
            f.write("P")
        bk = self.start()
        self.write("a", "A2")
        self.record(bk)
        before = snapshot(other)
        self.run_cmd("restore", "--backup", bk, "--repo", other, ok=False)
        self.env["REPO"] = other
        self.restore(bk)
        self.assertEqual(snapshot(other), before)
        self.assertEqual(self.read("a"), "A")

    def test_without_marker(self):
        """重大3: 目印がなければ record / restore / cleanup はしない。"""
        self.write("a", "1")
        bk = self.start()
        self.write("a", "2")
        os.remove(os.path.join(bk, ".refactor-guide-backup"))
        before = snapshot(self.repo), snapshot(bk)
        for command in ["record", "restore", "cleanup"]:
            self.run_cmd(command, "--backup", bk, ok=False)
        self.assertEqual((snapshot(self.repo), snapshot(bk)), before)

    def test_missing_or_broken_copy(self):
        """重大4: 控えが欠けている・壊れているなら、削除もしない。"""
        for damage in [os.remove, lambda p: Path(p).write_text("broken")]:
            self.write("a", "1")
            self.write("untouched", "u")
            bk = self.start()
            self.write("a", "2")
            self.write("new", "n")
            self.record(bk)
            with open(os.path.join(bk, "manifest.json")) as f:
                copy = json.load(f)["targets"]["untouched"]["copy"]
            damage(os.path.join(bk, "files", copy))
            self.assertIn("壊れています", self.refused(bk))
            os.remove(self.p("new"))

    def test_non_empty_folder(self):
        """重大4: 戻す位置のフォルダが空でなければ、何も消さない。"""
        self.write("a", "1")
        bk = self.start()
        os.remove(self.p("a"))
        self.write("a/inner", "n")
        self.write("new", "n")
        self.record(bk)
        self.write("a/from_test", "t")
        self.assertIn("空でない", self.refused(bk))

    def test_ignore_settings_change(self):
        """重大5: 無視の設定が変わっても、元からあるファイルは消さない。"""
        for change in [("sub/.gitignore", "!sec\n"), (".git/info/exclude", "")]:
            shutil.rmtree(self.repo)
            os.makedirs(self.repo)
            self.git("init", "-q")
            self.write("sub/a", "1")
            self.write("sub/sec", "secret")
            self.write(".git/info/exclude", "sec\n")
            before = snapshot(self.repo)
            bk = self.start()
            self.write(*change)
            self.assertNotIn("sub/sec", self.record(bk))
            self.restore(bk)
            self.assertEqual(snapshot(self.repo), before, change)

    def test_parent_replaced_by_link(self):
        """重大6: 親がリンクに置き換わったら、リンク先を触らない。"""
        out = os.path.join(self.tmp, "out")
        for files in [["src/a"], []]:
            shutil.rmtree(self.repo)
            shutil.rmtree(out, True)
            os.makedirs(out)
            with open(os.path.join(out, "a"), "w") as f:
                f.write("OUT")
            self.write("src/a", "1")
            bk = self.start(*files)
            shutil.rmtree(self.p("src"))
            os.symlink(out, self.p("src"))
            self.record(bk)
            before = snapshot(out)
            self.assertIn("リンクに置き換わって", self.refused(bk))
            self.assertEqual(snapshot(out), before)
        self.run_cmd("start", "--repo", self.repo, "--files", "src/a", ok=False)

    def test_restore_needs_record(self):
        """軽微: 記録を忘れたまま「戻せた」と報告しない。"""
        self.write("a", "1")
        bk = self.start()
        self.write("new", "n")
        self.assertIn("record がまだ", self.refused(bk))

    def test_moved_unbacked_file(self):
        """控えていないファイルが移動されたら、移動先を消さずに中止する。"""
        self.git("init", "-q")
        self.write(".gitignore", ".env\n")
        self.write("Src/a", "1")
        self.write("Src/.env", "secret")
        before = snapshot(self.repo)
        bk = self.start()
        os.rename(self.p("Src"), self.p("src"))
        self.assertIn("警告", self.record(bk))
        self.assertIn("手で戻して", self.refused(bk))
        os.rename(self.p("src/.env"), self.p(".env.tmp"))
        os.rename(self.p("src"), self.p("Src"))
        os.rename(self.p(".env.tmp"), self.p("Src/.env"))
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_folder_case_rename_with_unlisted_file(self):
        """軽微: フォルダ名の大文字小文字を戻せないときは、何も変えずに知らせる。"""
        self.write("Src/a", "1")
        self.write("Src/b", "1")
        if not os.path.exists(self.p("src")):
            self.skipTest("大文字小文字を区別するファイルシステム")
        bk = self.start("Src/a")
        os.rename(self.p("Src"), self.p("src"))
        self.record(bk)
        self.assertIn("名前だけが違う", self.refused(bk))

    def test_rerun_after_failure(self):
        self.write("a", "1")
        self.write("locked/b", "1")
        before = snapshot(self.repo)
        bk = self.start()
        self.write("a", "2")
        self.write("locked/b", "2")
        self.record(bk)
        os.chmod(self.p("locked"), 0o500)
        self.addCleanup(lambda: os.path.isdir(self.p("locked")) and os.chmod(self.p("locked"), 0o755))
        self.restore(bk, ok=False)
        os.chmod(self.p("locked"), 0o755)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)
        discarded = [p.read_text() for p in Path(bk, "discarded").rglob("*") if p.is_file()]
        self.assertIn("2", discarded)


class SecondReviewTest(Base):
    def insensitive(self):
        self.write("probe", "")
        found = os.path.exists(self.p("PROBE"))
        os.remove(self.p("probe"))
        return found

    def round_trip(self, bk, rel):
        before = snapshot(self.repo)
        self.write(rel, "broken")
        self.record(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_name_differs_from_git_index(self):
        """重大1: Git の一覧と大文字小文字が違っても控える（ファイル名・フォルダ名）。"""
        self.git("init", "-q")
        self.write("Foo.py", "1")
        self.write("Src/a", "1")
        self.git("add", "--", "Foo.py", "Src/a")
        os.rename(self.p("Foo.py"), self.p("foo.py"))
        os.rename(self.p("Src"), self.p("src"))
        self.write("foo.py", "uncommitted")
        self.write("src/a", "uncommitted")
        for rel in ["foo.py", "src/a"]:
            self.round_trip(self.start(), rel)

    def test_files_name_with_wrong_case(self):
        """重大1: --files の大文字小文字違いは、ディスク上の名前に直す。"""
        if not self.insensitive():
            self.skipTest("大文字小文字を区別するファイルシステムでは別のファイル")
        self.write("src/foo.py", "uncommitted")
        err = self.run_cmd("start", "--repo", self.repo, "--files", "SRC/Foo.py", err=True)
        self.assertIn("SRC/Foo.py → src/foo.py", err)
        self.round_trip(self.start("SRC/Foo.py"), "src/foo.py")

    def test_files_both_sides_of_case_rename(self):
        """重大1: 改名の前後を両方列挙する使い方は変えない。"""
        self.write("Foo.py", "1")
        before = snapshot(self.repo)
        err = self.run_cmd("start", "--repo", self.repo, "--files", "Foo.py", "foo.py", err=True)
        self.assertNotIn("直しました", err)  # 改名先を元の名前にまとめない
        bk = self.start("Foo.py", "foo.py")
        os.rename(self.p("Foo.py"), self.p("foo.py"))
        self.write("foo.py", "2")
        self.record(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_files_missing_is_reported(self):
        """重大1: まだ無いファイルは標準エラーで知らせ、stdout はパスだけ。"""
        self.write("foo.py", "1")
        r = subprocess.run([sys.executable, SCRIPT, "start", "--repo", self.repo, "--files", "foo.py", "fooo.py"],
                           env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.splitlines()), 1)
        self.assertTrue(os.path.isdir(r.stdout.strip()))
        self.assertIn("まだ無いファイル", r.stderr)
        self.assertIn("  fooo.py", r.stderr)
        self.assertNotIn("  foo.py", r.stderr)

    def test_ambiguous_disk_name(self):
        """重大1: ディスク上の名前が1つに決まらなければ中止する。"""
        sys.path.insert(0, os.path.dirname(SCRIPT))
        self.addCleanup(sys.path.remove, os.path.dirname(SCRIPT))
        import backup
        self.assertEqual(backup.on_disk("FOO", ({"foo"}, set())), "foo")
        for tree in [({"foo", "Foo"}, set()), (set(), set())]:
            with self.assertRaises(backup.Abort):
                backup.on_disk("FOO", tree)

    def nested(self, rel):
        self.write(rel + "/s", "committed")
        self.git("-C", rel, "init", "-q")
        self.git("-C", rel, "add", "--", "s")
        self.git("-C", rel, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "t")

    def test_nested_repositories(self):
        """重大2: 控えないフォルダを知らせ、中の新規ファイルを消さない。"""
        self.git("init", "-q")
        self.write("a", "1")
        self.nested("sub")
        self.git("add", "--", "sub")  # サブモジュールと同じ形（gitlink）
        self.nested("untracked")
        self.write("sub/s", "uncommitted")
        err = self.run_cmd("start", "--repo", self.repo, "--all", err=True)
        self.assertIn("中を控えていません", err)
        self.assertIn("  sub", err)
        self.assertIn("  untracked", err)
        bk = self.start()
        self.write("a", "2")
        self.write("sub/s", "broken")
        self.write("sub/new", "n")
        self.write("untracked/d/new", "n")
        self.nested("later")  # 控えの後に現れたリポジトリ
        out = self.record(bk)
        self.assertNotIn("新規", out)
        out = self.restore(bk)
        self.assertIn("中は戻していません", out)
        for rel in ["sub", "untracked", "later"]:
            self.assertIn("  " + rel, out)
        self.assertEqual(self.read("a"), "1")
        self.assertEqual([self.read(r) for r in ["sub/s", "sub/new", "untracked/d/new", "later/s"]],
                         ["broken", "n", "n", "committed"])

    def test_nested_repository_targets(self):
        """重大2: --repo や --files で指定すれば中も戻る。Git 外の --all は中も控えている。"""
        self.nested("sub")
        for mode in [["--all"], ["--files", "sub/s", "sub/new"]]:
            before = snapshot(self.repo)
            bk = self.run_cmd("start", "--repo", self.repo, *mode).strip()
            self.write("sub/s", "broken")
            self.write("sub/new", "n")
            self.record(bk)
            self.restore(bk)
            self.assertEqual(snapshot(self.repo), before)

    def test_restore_reports_names_and_discarded(self):
        """重大3: 戻した・消した名前と退避先を表示し、cleanup まで取り出せる。"""
        self.write("a", "1")
        self.write("user", "1")
        bk = self.start()
        self.write("a", "2")
        self.write("user", "user edit")
        self.write("usernew", "user new")
        self.record(bk)
        out = self.restore(bk)
        for line in ["書き戻し: a", "書き戻し: user", "削除: usernew", os.path.join(bk, "discarded")]:
            self.assertIn(line, out)
        saved = {p.name: p.read_text() for p in Path(bk, "discarded").rglob("*") if p.is_file()}
        self.assertEqual(saved, {"a": "2", "user": "user edit", "usernew": "user new"})
        self.assertIn(os.path.join(bk, "discarded"), self.restore(bk))

    def test_case_rename_of_link_and_read_only(self):
        """軽微: リンクと読み取り専用ファイルの大文字小文字だけの改名も戻る。"""
        self.write("Ro", "1")
        os.chmod(self.p("Ro"), 0o444)
        os.symlink("Ro", self.p("Link"))
        before = snapshot(self.repo)
        bk = self.start()
        os.rename(self.p("Ro"), self.p("ro"))
        os.rename(self.p("Link"), self.p("link"))
        self.record(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_vanished_and_rewritten_temporary_files(self):
        """軽微: 文書の対処（空ファイルを置く・不要な新規ファイルを消す）で復元できる。"""
        self.git("init", "-q")
        self.write(".gitignore", "cache/\n")
        self.write("a", "1")
        self.write("cache/c1", "tmp")
        bk = self.start()
        self.write("a", "2")
        os.remove(self.p("cache/c1"))
        self.write("cache/c2", "tmp")
        self.record(bk)
        self.write("cache/c2", "rewritten")
        self.assertIn("消えたまま", self.refused(bk))
        self.write("cache/c1", "")
        self.assertIn("記録した後に変わっています", self.refused(bk))
        os.remove(self.p("cache/c2"))
        self.restore(bk)
        self.assertEqual(self.read("a"), "1")

    def test_backup_location_inside_repo(self):
        """軽微: 控え場所が対象の中になるなら中止する。"""
        self.write("a", "1")
        self.env["TMPDIR"] = self.repo
        before = snapshot(self.repo)
        self.assertIn("対象フォルダの中", self.run_cmd("start", "--repo", self.repo, "--all", ok=False))
        self.assertEqual(snapshot(self.repo), before)

    def test_file_in_place_of_parent(self):
        """軽微: 親の位置に消せないファイルがあれば、何も変えない。"""
        self.write("a", "1")
        self.write("d/f", "1")
        bk = self.start("a", "d/f")
        self.write("a", "2")
        shutil.rmtree(self.p("d"))
        self.write("d", "unlisted")
        self.record(bk)
        self.assertIn("消せないファイル", self.refused(bk))


class ThirdReviewTest(Base):
    """控えたときに無かった名前が、フォルダになる場合。"""

    def split(self, *files):
        """ファイルをフォルダに分割して戻す。削除の順番が変わるよう、ハッシュの種を変えて繰り返す。"""
        for seed in ["0", "1", "2", "3"]:
            self.env["PYTHONHASHSEED"] = seed
            shutil.rmtree(self.repo)
            self.write("src/core.py", "original")
            before = snapshot(self.repo)
            bk = self.start(*files)
            os.remove(self.p("src/core.py"))
            self.write("src/core/a.py", "a")
            self.write("src/core/b.py", "b")
            out = self.record(bk)
            self.assertNotIn("新規: src/core", out.splitlines())
            yield bk, before

    def test_split_file_into_folder(self):
        """再現1: フォルダ名も列挙していても、1回目の restore で戻る。"""
        for bk, before in self.split("src/core.py", "src/core", "src/core/a.py", "src/core/b.py"):
            out = self.restore(bk)
            self.assertNotIn("そのままにした", out)
            self.assertEqual(snapshot(self.repo), before)

    def test_only_folder_listed(self):
        """再現2: フォルダ名だけを列挙した場合、中の新規ファイルは消さずに他を戻す。"""
        for bk, _ in self.split("src/core.py", "src/core/"):
            out = self.restore(bk)
            self.assertNotIn("そのままにした", out)
            self.assertEqual(self.read("src/core.py"), "original")
            self.assertEqual((self.read("src/core/a.py"), self.read("src/core/b.py")), ("a", "b"))

    def test_deleted_tracked_name_becomes_folder(self):
        """再現3: --all で、追跡中だが消えている名前がフォルダになる。"""
        self.git("init", "-q")
        self.write("bin", "1")
        self.write("a", "1")
        self.git("add", "--", "bin", "a")
        os.remove(self.p("bin"))
        before = snapshot(self.repo)
        bk = self.start()
        self.write("a", "2")
        self.write("bin/run", "n")
        self.record(bk)
        self.restore(bk)
        self.assertEqual(snapshot(self.repo), before)

    def test_recorded_file_becomes_folder(self):
        """記録でファイルだった位置が後からフォルダになったら、記録後の変更として中止する。"""
        for files in [[], ["a", "new"]]:
            shutil.rmtree(self.repo)
            self.write("a", "1")
            bk = self.start(*files)
            self.write("a", "2")
            self.write("new", "n")
            self.record(bk)
            os.remove(self.p("new"))
            self.write("new/user", "u")
            self.assertIn("記録した後に変わっています", self.refused(bk))

    def test_git_inside_folder_to_remove(self):
        """消すフォルダに .git があれば、途中で失敗せず、何も変えずに中止する。"""
        for inner in ["x/.git/HEAD", "x/.git", "x/d/.git"]:
            shutil.rmtree(self.repo)
            self.write("a", "1")
            self.write("x", "1")
            bk = self.start()
            self.write("a", "2")
            os.remove(self.p("x"))
            self.write(inner, "g")
            self.record(bk)
            self.assertIn("空でない", self.refused(bk))


class FourthReviewTest(Base):
    def linked_to_folder(self, inner="m.py"):
        """リンクだった lib を本物のフォルダに変え、z/f も編集して記録する。控え時の状態と控え場所を返す。"""
        shutil.rmtree(self.repo)
        self.write("shared/m.py", "shared")
        self.write("other/m.py", "other")
        self.write("real/m.py", "real")
        os.symlink("../real", self.p("shared/sub"))
        os.symlink("shared", self.p("lib"))
        self.write("z/f", "1")
        before = snapshot(self.repo)
        bk = self.start()
        os.remove(self.p("lib"))
        self.write("lib/" + inner, "new")
        self.write("z/f", "2")
        self.record(bk)
        return before, bk

    def relink(self, to):
        if os.path.islink(self.p("lib")):
            os.remove(self.p("lib"))
        elif os.path.isdir(self.p("lib")):
            shutil.rmtree(self.p("lib"))
        os.symlink(to, self.p("lib"))

    def rerun(self, inner):
        for seed in map(str, range(8)):
            self.env["PYTHONHASHSEED"] = seed
            before, bk = self.linked_to_folder(inner)
            os.chmod(self.p("z"), 0o555)
            self.addCleanup(lambda: os.path.isdir(self.p("z")) and os.chmod(self.p("z"), 0o755))
            self.restore(bk, ok=False)
            os.chmod(self.p("z"), 0o755)
            # 処理順によらず「lib は戻り、z/f は未処理」の状態にする
            self.relink("shared")
            self.assertEqual(self.read("z/f"), "2")
            self.restore(bk)
            self.assertEqual(snapshot(self.repo), before, seed)

    def test_rerun_after_link_was_restored(self):
        """リンクを戻した後で失敗しても、再実行で全件戻る。リンク先の中は変えない。"""
        self.rerun("m.py")

    def test_rerun_with_link_inside_link_target(self):
        """戻したリンクの先にさらにリンクがあっても、再実行で全件戻る。shared と real は変えない。"""
        self.rerun("sub/m.py")

    def test_rerun_after_ignored_link_was_restored_by_hand(self):
        """控えの対象外のリンクを本物のフォルダに変えても、手で戻せば restore できる。shared は変えない。"""
        for seed in map(str, range(8)):
            self.env["PYTHONHASHSEED"] = seed
            shutil.rmtree(self.repo)
            self.write("shared/m.js", "shared")
            self.write(".gitignore", "node_modules\n")
            self.write("z/f", "1")
            os.symlink("shared", self.p("node_modules"))
            self.git("init", "-q")
            before = snapshot(self.repo)
            bk = self.start()
            os.remove(self.p("node_modules"))
            self.write("node_modules/m.js", "new")
            self.write("z/f", "2")
            self.record(bk)
            self.assertIn("控えていないファイルが消えたまま", self.refused(bk))
            self.assertEqual(self.read("shared/m.js"), "shared")
            shutil.rmtree(self.p("node_modules"))
            os.symlink("shared", self.p("node_modules"))
            self.restore(bk)
            self.assertEqual(snapshot(self.repo), before, seed)

    def test_link_to_another_place_aborts(self):
        _, bk = self.linked_to_folder()
        self.relink("other")
        self.assertIn("親フォルダがリンクに置き換わっています", self.refused(bk))

    def test_folder_replaced_by_link_aborts(self):
        self.write("shared/m.py", "shared")
        self.write("lib/m.py", "1")
        bk = self.start()
        self.write("lib/m.py", "2")
        self.record(bk)
        self.relink("shared")
        self.assertIn("親フォルダがリンクに置き換わっています", self.refused(bk))


class RefusalTest(Base):
    def test_bad_paths(self):
        self.write("d/f", "1")
        self.write(".git/x", "1")
        with open(os.path.join(self.tmp, "outside"), "w") as f:
            f.write("o")
        for bad in ["../outside", "d/../../outside", os.path.join(self.tmp, "outside"), ".git/x", "d", "."]:
            self.run_cmd("start", "--repo", self.repo, "--files", bad, ok=False)
        self.run_cmd("start", "--repo", self.repo, ok=False)
        self.run_cmd("start", "--repo", self.repo, "--all", "--files", "d/f", ok=False)
        self.assertEqual([n for n in os.listdir(self.tmp) if n.startswith("refactor-guide.")], [])

    def test_cleanup_inside_repo(self):
        self.write("a", "1")
        bk = self.start()
        inside = self.p("copied backup")
        shutil.copytree(bk, inside)
        for target in [inside, self.repo, self.tmp]:
            before = snapshot(target)
            self.run_cmd("cleanup", "--backup", target, ok=False)
            self.assertEqual(snapshot(target), before)


if __name__ == "__main__":
    unittest.main()
