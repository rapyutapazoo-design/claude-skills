本ファイルは `SKILL.md` の「[7] マージ判定ゲート」「[8] 完了報告」から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

# 手動確認・手順チェックリスト

フックのコードでは強制できない手順（G2 再実行・`reviewed_head` 更新・stale 整理）を、実行中に自己点検し、変更後に手で確認するためのチェックリスト。自動テストで担保される範囲は各項に併記する。

## G7（ベース進行時）の自己点検

`git fetch` の結果、ベースが `base_sha` から進んでいたときに、gate.json を書く前に確認する。

- □ `git fetch` の後、`origin/<base>`（リモートなしならローカル base）と `base_sha` を比べた
- □ G5 と G6 は取り込み**前**の `<base_sha>...HEAD` で評価済み
- □ G3 のクリーン判定は取り込み前に記録済み
- □ `git merge-tree --write-tree <base> <work>` でコンフリクトが無いことを確認した
- □ 取り込みは自分で作ったマージコミット1つだけ
- □ G2 を再実行し、test.log に**取り込み後**の出力と終了コードを追記した
- □ G2 に合格した場合だけ `reviewed_head` を取り込みコミットに更新し、`updated_at` も更新した
- □ G3 の HEAD 照合と G4 は更新後の HEAD で評価した
- □ リモートありなら gate.json を書く前に `git push origin <work>` した
- □ `head_sha` は最後に `git rev-parse` で取った
- □ G7 の evidence に取り込みコミットの SHA と「gate-merge.md 手順完了」を書いた
- □ G2 再実行が不合格なら push せず PR 止め

### 自動テストとの対応

`auto-flow/hooks/tests/test_git_guard.py` の `test_G7_base_advanced_merge_flow`（config/shim の2モードで実行）が、次の部分を担保する。

- リモート main が進む → 作業ブランチにベースをマージ（親2つ）→ 新しい `head_sha` で gate → main を ff 同期 → ff merge → push が通ること
- 取り込み後にレビューを経ていないコミットを足した場合、ff merge が拒否され main が変わらないこと

手順でしか担保できない部分（上の項目のうち G2 再実行・`reviewed_head` 更新・G5/G6 の評価順・evidence の記載）は、フックが強制しない。SKILL.md の手順を守って自己点検すること。

## G7 のサンドボックス再現手順（手動、約5分）

1. 一時ディレクトリに bare リモートを作り、そこからクローンを2つ作る（`work` と `other`）。`main` に初期コミットを置いて push する。
2. `work` で `python3 ~/.claude/skills/auto-flow/hooks/install_guards.py install --repo . --session test-session --run-id <ID> --mode config` を実行する。
3. `work` で作業ブランチ `auto-flow/<slug>` を作り、`.auto-flow/<ID>/state.json`（`status: running`、`base_branch`・`base_sha`・`work_branch`、`updated_at` は現在時刻、`auth_id` は install の JSON の値）を置く。作業ブランチに1コミットする。
4. `other` で `b.txt` をコミットして `git push origin main` し、リモート main を進める。
5. `work` で `git fetch origin` → `git merge --no-edit origin/main`（取り込み。親が2つ）→ テストを再実行 → `state.json` の `reviewed_head` を取り込みコミットに更新 → `gate.json`（`head_sha` は取り込み後の HEAD）を書く。
6. `git switch main && git pull --ff-only && git merge --ff-only <work> && git push origin main` が成功し、`main` とリモート main が取り込みコミットに一致することを確認する。
7. 否定確認: 手順4〜5をやり直し、gate を書いた後に `git commit --allow-empty -m unreviewed` を足してから同じ ff merge を試す。拒否され、main が変わらないこと。

期待結果: 6 が成功し、7 が拒否される。1〜3 の準備は `auto-flow/hooks/tests/_util.py` の fixture と同じ構成。

## TTL 24h

フック側は既存テストで担保されている。

| 確認内容 | テスト |
|---|---|
| 25時間経過した running は素通り | `test_git_guard.py` の `test_stale_running_passes_through` |
| 23時間（または started が古くても updated が新しい）は拒否 | `test_git_guard.py` の `test_fresh_running_still_denied` |
| 時刻が解釈できなければ拒否（fail closed） | `test_git_guard.py` の `test_unparsable_times_fail_closed` |
| PreToolUse 側の stale 許可 | `test_af_guard.py` の `test_stale_running_allowed` |
| 未来時刻は stale 扱いにしない | `test_af_guard.py` の `test_future_is_not_stale` |
| stale running でも uninstall 可 | `test_install_guards.py` の `test_uninstall_allowed_when_stale_running` |
| `resumed_at` で再び有効になる | `test_auth.py` の `test_resumed_at_allows` |

オーケストレーター側の手順は手動確認する。

- □ `.auto-flow/<ID>/state.json` を `running` かつ `updated_at` 25時間前にして新しく起動 → [0]-1a で `aborted` かつ `stale (TTL 24h)` に整理され、開始宣言に「🧹」行が出る
- □ `updated_at` が未来や解釈不能なものは触られない
- □ その実行を「auto-flow 再開」すると install 後に `updated_at`・`resumed_at` が更新され、直後のガードが「running（非 stale）」として働く
- □ 長いフェーズ（[4] など）の後に `updated_at` が更新されている

## 使う場面

- SKILL.md や hooks を変更したとき
- Claude Code を更新した後
- 初めて G7 取り込みが起きた実行の後
