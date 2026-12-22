# 控えと復元の手順

段階3でテストを作る前と、段階4の最初の控えの前に読みます。

## 共通の約束
- `REPO` は対象フォルダ、`BK` は控え場所です。どちらも絶対パスです。
- 変数はコマンドの実行をまたいで残りません。`BK` のパスを控え、毎回 `REPO='...'` `BK='...'` を指定し直します。
- 一覧ファイルは1行に1ファイルで、`REPO` からの相対パス（`./` 付き）です。絶対パスや `..` を含む行があれば中止します。
- 改行を含むファイル名は対象外です。
- 控えは項目ごとに新しく作ります。
- どれかが失敗したら先へ進まず、控えは消しません。

## 使う順番
1. `make-backup-dir`
2. 対象の一覧を `"$BK/targets.txt"` に用意する
3. `backup`
4. 1項目だけ編集する
5. `record-new`（テストより前）
6. テスト。失敗したら `restore`、`verify`、テストの再実行
7. 全項目の確認が終わったら `cleanup`

## 対象の一覧の決め方
- 対象が事前に決まるときは、変更・作成・削除・改名の前と後のファイルを `targets.txt` に手で列挙します。
- 決まらないとき（`/simplify` を含む）は、`list-git` か `list-nogit` で範囲全体を控えます。
- 大文字と小文字だけを変える改名は、範囲全体を控えます。

## 例

### 控え場所を作る
<!-- example:make-backup-dir -->
```bash
set -eu
: "${REPO:?}"
BK=$(mktemp -d "${TMPDIR:-/tmp}/refactor-guide.XXXXXX")
case "$(cd "$BK" && pwd -P)/" in
  "$(cd "$REPO" && pwd -P)"/*) rmdir "$BK"; printf '控え場所が対象フォルダの中です\n' >&2; exit 1 ;;
esac
: > "$BK/.refactor-guide-backup"
printf '%s\n' "$BK"
```

### 一覧を作る（Git リポジトリ）
`record-new` 用に取り直すときは `LIST="$BK/after.txt"` を指定します。

<!-- example:list-git -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
LIST="${LIST:-$BK/targets.txt}"
git -C "$REPO" ls-files -z --cached --others --exclude-standard > "$BK/list.z"
while IFS= read -r -d '' f; do
  case "$f" in *'
'*) printf '改行を含む名前は対象外です\n' >&2; continue ;; esac
  if [ -L "$REPO/$f" ] || [ -f "$REPO/$f" ]; then printf './%s\n' "$f"; fi
done < "$BK/list.z" > "$LIST"
```

ignore 対象（Git が無視するファイル）は一覧に入りません。編集する予定があれば `targets.txt` に手で足します。

### 一覧を作る（Git でないフォルダ）
依存物・生成物は除きます。除く名前がソースのフォルダに使われていないか、先に確認します。使われていれば、そのファイルを手で足します。

<!-- example:list-nogit -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
LIST="${LIST:-$BK/targets.txt}"
cd "$REPO"
find . \( -type d \( -name node_modules -o -name .git -o -name .venv -o -name venv \
  -o -name __pycache__ -o -name dist -o -name build -o -name .next -o -name target \) -prune \) \
  -o \( \( -type f -o -type l \) -print0 \) > "$BK/list.z"
while IFS= read -r -d '' f; do
  case "$f" in *'
'*) printf '改行を含む名前は対象外です\n' >&2; continue ;; esac
  printf '%s\n' "$f"
done < "$BK/list.z" > "$LIST"
```

### 控えを取る
権限と更新時刻を保ち、リンクはリンクのまま控えます。

<!-- example:backup -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
[ -f "$BK/.refactor-guide-backup" ] && [ -f "$BK/targets.txt" ]
[ ! -e "$BK/existed.txt" ] || { printf '控え済みです。新しい控え場所を作ってください\n' >&2; exit 1; }
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in ''|.|./|/*) printf '不正な行: %s\n' "$line" >&2; exit 1 ;; esac
  case "/$line/" in */../*) printf '不正な行: %s\n' "$line" >&2; exit 1 ;; esac
done < "$BK/targets.txt"
cd "$REPO"
mkdir -p "$BK/files"
: > "$BK/existed.txt"; : > "$BK/absent.txt"; : > "$BK/new.txt"
while IFS= read -r line || [ -n "$line" ]; do
  rel="${line#./}"
  if [ -L "./$rel" ] || [ -f "./$rel" ]; then
    mkdir -p "$(dirname "$BK/files/$rel")"
    cp -pR "./$rel" "$BK/files/$rel"
    printf './%s\n' "$rel" >> "$BK/existed.txt"
  elif [ -e "./$rel" ]; then
    printf 'ファイルではありません: %s\n' "$rel" >&2; exit 1
  else
    printf './%s\n' "$rel" >> "$BK/absent.txt"
  fi
done < "$BK/targets.txt"
```

### 新しく作ったファイルを記録する
編集の直後、テストを実行する前に使います（テストの出力物を混ぜないため）。範囲を丸ごと控えた場合は、先に `LIST="$BK/after.txt"` で一覧を取り直します。手で列挙した場合は、作成・改名先がすべて `absent.txt` にあるか確認し、足りなければ追記します。

<!-- example:record-new -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
[ -f "$BK/existed.txt" ]
cd "$REPO"
if [ -f "$BK/after.txt" ]; then
  # 無視の設定が変わると、元からあるファイルが「新規」に見えるので中止する
  while IFS= read -r line; do
    case "$line" in */.gitignore)
      cmp -s "$line" "$BK/files/${line#./}" || { printf '.gitignore が変わりました。new.txt を手で書いてください\n' >&2; exit 1; } ;;
    esac
  done < "$BK/existed.txt"
fi
: > "$BK/new.raw"
while IFS= read -r line || [ -n "$line" ]; do
  if [ -L "$line" ] || [ -f "$line" ]; then printf '%s\n' "$line" >> "$BK/new.raw"; fi
done < "$BK/absent.txt"
if [ -f "$BK/after.txt" ]; then
  LC_ALL=C sort -u "$BK/targets.txt" > "$BK/before.sorted"
  LC_ALL=C sort -u "$BK/after.txt" > "$BK/after.sorted"
  LC_ALL=C comm -13 "$BK/before.sorted" "$BK/after.sorted" >> "$BK/new.raw"
fi
LC_ALL=C sort -u "$BK/new.raw" > "$BK/new.txt"
cat "$BK/new.txt"
```

表示された一覧に、自分が作っていないファイルがあれば `new.txt` から外します。

### 戻す
順番は、(1) `new.txt` のファイルを削除、(2) 元のファイル位置が空フォルダになっていれば `rmdir`、(3) 控えからコピーし戻す、です。`new.txt` にないファイルは削除しません。テストの出力物やユーザーが作ったファイルを消さないためです。戻した後は `verify` とテストを再実行します。整理で作った空フォルダは残ることがあります。

<!-- example:restore -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
[ -f "$BK/.refactor-guide-backup" ] && [ -f "$BK/existed.txt" ] && [ -f "$BK/new.txt" ]
for list in "$BK/existed.txt" "$BK/new.txt"; do
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|.|./|/*) printf '不正な行: %s\n' "$line" >&2; exit 1 ;; esac
    case "/$line/" in */../*) printf '不正な行: %s\n' "$line" >&2; exit 1 ;; esac
  done < "$list"
done
cd "$REPO"
while IFS= read -r line || [ -n "$line" ]; do
  rel="${line#./}"
  if [ -L "./$rel" ] || [ -f "./$rel" ]; then rm -f "./$rel"; fi
done < "$BK/new.txt"
while IFS= read -r line || [ -n "$line" ]; do
  rel="${line#./}"
  if [ -d "./$rel" ] && [ ! -L "./$rel" ]; then
    find "./$rel" -depth -type d -empty -exec rmdir {} \;
    [ ! -e "./$rel" ] || { printf '空でないフォルダがあります: %s\n' "$rel" >&2; exit 1; }
  fi
done < "$BK/existed.txt"
while IFS= read -r line || [ -n "$line" ]; do
  rel="${line#./}"
  mkdir -p "$(dirname "./$rel")"
  rm -f "./$rel"
  cp -pR "$BK/files/$rel" "./$rel"
done < "$BK/existed.txt"
```

### 一致を確かめる
不一致があれば非0で終了します。

<!-- example:verify -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
[ -f "$BK/existed.txt" ] && [ -f "$BK/new.txt" ]
cd "$REPO"
ng=0
while IFS= read -r line || [ -n "$line" ]; do
  rel="${line#./}"
  if [ -L "$BK/files/$rel" ]; then
    [ -L "./$rel" ] && [ "$(readlink "./$rel")" = "$(readlink "$BK/files/$rel")" ] || { printf '不一致: %s\n' "$rel"; ng=1; }
  else
    [ ! -L "./$rel" ] && cmp -s "./$rel" "$BK/files/$rel" || { printf '不一致: %s\n' "$rel"; ng=1; }
  fi
done < "$BK/existed.txt"
while IFS= read -r line || [ -n "$line" ]; do
  if [ -e "$line" ] || [ -L "$line" ]; then
    # 大文字小文字を区別しない環境では、元のファイルと同じ実体なら問題なし
    same=$(grep -ixF -e "$line" "$BK/existed.txt" | head -n 1) || same=''
    [ -n "$same" ] && [ "$line" -ef "$same" ] || { printf '残っています: %s\n' "$line"; ng=1; }
  fi
done < "$BK/new.txt"
exit "$ng"
```

### 控えを消す
目印ファイルがある控え場所だけを削除します。

<!-- example:cleanup -->
```bash
set -eu
: "${REPO:?}" "${BK:?}"
[ -f "$BK/.refactor-guide-backup" ] || { printf '控え場所ではありません: %s\n' "$BK" >&2; exit 1; }
rm -rf "$BK"
```
