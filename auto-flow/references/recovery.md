本ファイルは `SKILL.md` の「再開・中止」「[8] 完了報告」「縮退モード」から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

## 再開

### 再開

0. **原文照合**: [0]-1 と同じく、ユーザーの直近の発話（スラッシュ起動ならその原文）に起動語のいずれかが文字どおり含まれるか確認する。含まれない、または主旨が言及・質問・検討・改善依頼なら、何も変更せず1行返して終了する（「再開」「resume」単独は不可）。
1. `.auto-flow/` で最新の次の実行を探す: status ∈ {running, stopped, failed}、(a) `completed` かつ `stop_reason` が G 番号（`G1`〜`G8`＝PR止め）、(b) `aborted` かつ `stop_reason` が `"stale (TTL 24h)"`。次は対象外: `phase: "0-stash"`、`degraded: true`、マージ完了、`stop_reason: "user abort"`。
2. state.json の `phase` から再開し、既存の成果物ファイルを入力として読み込む。引き継ぎは `handoff.md` を正とし、`~/.claude/handoff/` は再探索しない（[0] 引き継ぎ探索はやり直さない）。
3. 作業ブランチに `git switch` してから進める（`degraded: true` なら本手順全体を省略）。再開時は stash を一切触らない（復元は [8] の手順に従う）。switch の前に `git status --porcelain` を確認し、空でなく、かつ現在ブランチが `work_branch` でない場合は、何も変更せず停止して報告する（status は変更せず、`stop_reason` も書き換えない。報告に理由と「クリーンにして再実行」を明記する）。現在ブランチが `work_branch` なら、dirty は auto-flow 自身の未コミット変更とみなし、`git switch` 不要でそのまま進める。
4. `degraded: true` ならガード再設置は省略し、status を running に戻して `updated_at`・`resumed_at` を設定するだけにする。それ以外は status を running に戻す前に `install_guards.py install --repo . --session "${CLAUDE_SESSION_ID}" --run-id <既存ID>` を実行する（同 run_id の旧認可は install が必ず失効させる。G8 の認可なしはこの再実行で復旧する）。JSON の `authorized` が true なら `auth_id` を更新、**false なら state.json の `auth_id` を null にする**（PR 止めで続行）。その後 status を running に戻し（`stop_reason` は null にする）、`updated_at`（更新しないと再開直後に再失効する）と `resumed_at` を install 後に設定する。対象が PR止め（completed＋G 番号）の場合の `phase` は 4a の結果に従い（照合一致時のみ `"7-gate"`）、[7] を1回だけ再判定する（残っている `gate.json` は上書き。不合格なら同じ PR止めで終わる。無限ループにしない）。
4a. **レビュー済み HEAD の照合**（`degraded: true` なら省略。**手順4より前、手順3の直後に実行する**。番号は 4a だが順序は 3→4a→4）: phase が "6-security" 以降（PR止め・stale を含む）の再開では、リモートがあれば `git fetch origin <work_branch>` し、リモート先端がローカルと異なれば `git merge --ff-only origin/<work_branch>` で取り込む（ff できなければ、state.json を何も変更せず停止し報告する。fetch 自体が失敗した場合［ブランチ削除済み・オフライン］はローカル HEAD と `reviewed_head` の照合のみで続行し、報告に書く）。その後 `git rev-parse <work_branch>` が `reviewed_head` と一致し、かつ作業ツリーがクリーン（`.auto-flow` を除く）な場合だけ記録された phase（PR止めは "7-gate"）から進む。不一致・null・dirty なら、PR止め後の手動コミット・PR 上の修正・未コミット編集などレビュー・safe-push を経ていない変更があるとみなし、`reviewed_head: null`・`phase: "5-review"`・`review_rounds: 0` に戻して [5]→[6]→[7] を通す（判定に使った値は報告に書く）。G1 起因（`options.no_merge`）の PR止めは再開しても同じ結果になるため、報告に PR を手動マージするよう案内する。
5. PR止めからの再開は手順1・4・4a で自動化済み（state.json の手編集は不要）。ただし起動時に stash を退避した実行では、PR止めの完了時に [8] が元ブランチへ戻ってユーザーの変更を復元しているため、再開すると手順3の dirty 判定で停止する（既知の制約。ユーザーが変更をコミットまたは退避してから再開する）。


## 中止

### 中止

「auto-flow 中止」で未完了の実行を中止し、元の状態へ戻す。

1. 原文照合（再開の手順0と同じ）。言及・質問なら何も変更しない。
2. 対象は最新の未完了実行（running/stopped/failed。`phase: "0-stash"` は除外）。
3. **先に** state.json を `status: aborted`・`stop_reason: "user abort"`・`updated_at` 更新にする（フックを非作動にしてから git 操作）。
4. 現在ブランチが `work_branch` 以外で dirty なら、何も退避せず手順5の `git switch` を試し、失敗したら報告のみで止める（state は aborted のまま）。`work_branch` で dirty なら `git stash push -u -m "auto-flow-abort-<ID>"` で退避し（元の `stash_ref` とは別）、その SHA を報告に書く（自動復元しない）。
5. 元の位置へ戻る（`orig_branch` あり→`git switch`、null→`git switch --detach <orig_head>`）。stash は [8] の復元手順1〜3で復元する。
6. [0] で consumed にした handoff を adopted に戻す。元ファイル（`~/.claude/handoff/<repo-key>/<state.handoff.file>`）の frontmatter の `consumed_by` が当該 run_id と一致する場合のみ、`status` と `consumed_by: null` の2行だけを変更する。元ファイルが無ければ省略し、報告に書く。plan の `design_ref` が指す design も同条件（`consumed_by` 一致）で同様に戻す。
7. 作業ブランチは削除せず残す。
8. [8] の通知を送る。

`degraded: true` の場合は git 操作（手順4・5・7）を省略する。

## stash 復元

**stash の復元**（`stash_ref` があるときのみ。マージまたは PR 止めの完了後、state.json を `completed` にした後の**最後の手順**として実行する）: `completed` で終わった場合と user abort（中止）の場合に、次の順で復元する。
1. 元の位置へ戻る: `orig_branch` があれば `git switch <orig_branch>`、null（detached HEAD）なら `git switch --detach <orig_head>`。`orig_branch`・`orig_head` がともに null なら復元せず stash を残して報告に書く。
2. `git stash list --format='%gd %H'` で `stash_ref` の SHA に一致するエントリの `stash@{n}` を特定する（一致なしなら復元せず報告に書く）。
3. `git stash pop stash@{n}` で復元する。成功したら state.json の `stash_ref` を null にし `stash_restored: true` を記録する。

pop が競合した場合、および `stopped`/`failed` の場合は stash を残し、同じ復元手順（上記1〜3）を報告に書く。

## 縮退モード

### 縮退モード（Git リポジトリなし）

[0]-2 で `git rev-parse --show-toplevel` が失敗したときの実行形態。git init はしない。

- 実行フェーズは [1]〜[5']（調査・検討・計画・実装・レビュー・自動修正）のみ。ガード設置・ブランチ作成・引き継ぎ探索（`handoff: null`）・[6] セキュリティチェック&push・[7] マージ判定ゲートは省略する。
- [4]・[5'] は git 前提の記述（作業ブランチ・git add 等）を無視し、cwd で直接作業する。
- [5] のレビュー入力は git diff ではなく、impl.md（・fix-N.md）の変更ファイル一覧とそのファイルの現在内容とする。
- 終了時、state.json は `status: completed`・`stop_reason: "degraded"`・`degraded: true` に更新する（マージ・push は行われない）。
- [8] の完了報告に「Git なしのため未マージ（変更は作業ディレクトリに反映済み）」と明記する。
- `completed`＋`stop_reason: degraded` は再開対象外。
- Git がないため変更は元に戻せない。そこで [4] 実装の開始前に、変更予定ファイル（plan.md または課題文から特定）を `.auto-flow/<ID>/backup/` に元のパス構造のままコピーして退避する。報告にも backup の場所を書く。

**縮退モード**（`degraded: true`）の場合は、報告に「Git なしのため未マージ」と明記し、[6][7] の行は「省略（縮退モード）」とする。
