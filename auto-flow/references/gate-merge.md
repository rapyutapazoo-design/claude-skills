本ファイルは `SKILL.md` の「[7] マージ判定ゲート」から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

## G7 ベース取り込み

| ID | 条件 |
|---|---|
| **G7** | `git fetch` 後、ベースが `base_sha` から進んでいない。進んでいる場合（比較対象は `origin/<base>`、リモートなしならローカル base）は `git merge-tree --write-tree <base> <work>` でコンフリクトなしを確認し、作業ブランチにベースをマージして G2 を再実行し、G2 再実行が合格した場合のみそのマージコミットを `reviewed_head` に記録する（オーケストレーター自身がコンフリクトなしで作ったベース取り込みのみ。他のコミットは含めない）。G3 の HEAD 照合と G4 は G7 の後に、更新後の HEAD で評価する（G3 のクリーン判定は G7 の前に済ませる）。コンフリクトありは不合格。ベースを取り込んで G2 再実行が合格した場合のみ、リモートありなら gate.json 書き込み前に `git push origin <work>` で作業ブランチを最新化する（不合格なら push しない） |

## マージ手順の詳細

判定後、`gate.json` を書く（`head_sha` は最後に取得）。以降は作業ブランチに**コミットを追加しない**（追加すると鮮度切れで関所に拒否される）。

- **全合格（decision=merge）→ マージ手順**:
  - リモートあり＋gh あり: リモートの作業ブランチ先端が `head_sha` と一致していること（G7 取り込み後は push 済み）を確認 →（作業ブランチに既存 PR（`gh pr list --head <work>`）があれば新規作成せず再利用）`gh pr create --base <base> --head <work>` → `gh pr merge --merge --match-head-commit <head_sha> --delete-branch`
  - リモートあり＋gh なし: `git switch <base> && git pull --ff-only && git merge --ff-only <work> && git push origin <base>`
  - リモートなし: `git switch <base> && git merge --ff-only <work>`
  - ff できない場合は `--no-ff` マージを許可する。ガードが通すのは、新しい値が `head_sha` そのもの、または「親がちょうど2つで、更新前の値（≠`head_sha`）と `head_sha` の組」である真のマージコミット（ff 後の `--no-ff`・オクトパスは不可）（push では更新前のリモート先端が祖先であること）、およびリモートの実際の先端（`git ls-remote`）と一致する ff 同期だけ。
- **不合格（decision=pr）→ PR 作成で停止**: リモートと gh があれば `gh pr create`（本文に不合格の G 番号と根拠。既存 PR があれば新規作成せず本文を更新する）。無ければブランチ push まで。
- ガードに拒否された場合は gate.json を見直す（鮮度切れなら再判定）。それ以外の回避は禁止。
