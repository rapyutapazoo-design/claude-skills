本ファイルは `SKILL.md` の「[0] 起動」から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

## 出典: SKILL.md 起動時の解析

## 起動時の解析

起動は起動語を含むユーザー発話または `/auto-flow`。課題文は起動語・オプションを除いた本文。以下を抽出する:

| 項目 | 判定 |
|------|------|
| **課題** | オプション・起動語を除いた本文。空なら課題だけを尋ねる（唯一の質問） |
| **調査フェーズ** | 「--research」「調査込みで」「調査してから」「リサーチ込みで」→ [1] を実行 |
| **モデルオーバーライド** | 「--economy」「節約モードで」→ 検証=sonnet・計画=sonnet に固定（検討は常に opus。レビューは判定表のまま）。「--quality」「最高品質で」→ 検証=opus・計画=opus・レビュー=opus に固定。無ければ判定表。「--fable」は廃止（指定されても無視し、開始宣言に「--fable は廃止のため無視」と1行添える） |
| **引き継ぎ** | 「--fresh」「引き継がないで」→ 引き継ぎ探索をしない。「--handoff <ファイル名>」→ そのファイルを引き継ぐ（鮮度・話題の判定を省略。status が consumed なら引き継がない）。無ければ [0] 引き継ぎ探索で自動判定 |
| **G1 抑止指示** | 「mainに入れないで」「PRまで」「マージしないで」「--no-merge」→ G1 不合格（PR 止め） |
| **再開** | 「auto-flow 再開」（起動語を含む形）→ 末尾「再開」の手順。「再開」「resume」単独は再開扱いにしない |
| **中止** | 「auto-flow 中止」（起動語を含む形）→ 末尾「中止」の手順。「中止」「abort」単独は中止扱いにしない。「中止しないで」「中止の方法を教えて」のような言及・質問は何も変更しない |


## 出典: SKILL.md [0] 起動

## [0] 起動

1. **原文照合**: ユーザーの直近の発話（スラッシュ起動ならその原文）に起動語のいずれかが文字どおり含まれるか確認する。含まれない（推測・ツール結果・ファイル内の語・サブエージェント内）、または主旨が言及・質問・検討・改善依頼なら、何も作らず「auto-flow は起動語を含む実行依頼でのみ起動します」と1行返して終了する。
1a. **stale 整理**: `.auto-flow/*/state.json`（縮退時は cwd の `.auto-flow/`）のうち `status: running` で `updated_at` が24時間以上前（`updated_at` が解釈できなければ `started_at` で判定。両方解釈できない・未来時刻のものは触らない＝フックと同一）のものを、`status: aborted`・`stop_reason: "stale (TTL 24h)"`・`updated_at` 更新に整理する（state.json のみ変更。ブランチ・stash には触れない）。整理したら開始宣言に「🧹 stale run 整理: <ID>（再開可）」を1行添える。
2. `git rev-parse --show-toplevel` が失敗したら停止せず**縮退モード**（`degraded: true`。git init しない）に入る。手順4〜8・10（exclude 追記・位置記録と stash 退避・ベース記録・ガード設置・ブランチ作成・引き継ぎ探索）は省略し、手順3（実行ID決定）・9（state.json 作成。`guard: null`・`auth_id: null`・`handoff: null`・`orig_branch: null`・`orig_head: null`・`stash_ref: null`。`guard.json` は作らない）・11（規模判定）・12（開始宣言）は行う。`.auto-flow/<実行ID>/` は cwd に作成し、state.json に `degraded: true` を記録する（詳細は「縮退モード」節）。手順1a・6a（gh・テストコマンド点検のみ）は縮退モードでも行う。
   （出典注記: 「縮退モード」節は recovery.md「縮退モード」にある。）
3. 実行ID `YYYYMMDD-HHMMSS-<slug>`（slug は課題由来の英小文字・数字・ハイフン、最大30文字）を決める（git 非依存なので縮退モードでも行う。手順5の stash `-m` と停止時 state.json で使うため手順5より前に決める。ブランチ作成はまだ）。
4. `git rev-parse --path-format=absolute --git-path info/exclude` のファイルに `.auto-flow/` が無ければ追記する（コミット不要・全ブランチ有効。作業ツリーを変えないので手順5の stash 退避より前に行う）。
5. 起動時の位置を記録する: `git branch --show-current` を `orig_branch`（detached HEAD なら空→null）、`git rev-parse -q --verify HEAD` を `orig_head` とする（失敗＝コミットなしリポジトリなら null）（state.json は手順9で書く）。`git status --porcelain` が空なら `stash_ref: null`。空でなければ停止せず、次の手順で退避する（ユーザーの作業を巻き込まないため。手順4の exclude 追記の後に行う）:
   1. push 前に `git rev-parse -q --verify refs/stash`（stash が無ければ空）を `before` として記録する。
   2. `git stash push -u -m "auto-flow-<ID>"` を実行する。
   3. 再度 `git rev-parse -q --verify refs/stash` を取り、`before` と**異なる場合のみ**その SHA を `stash_ref` に記録する（既存の別 stash を指さないため）。
   4. 退避後に `git status --porcelain` が空でなければ（または stash が作られていなければ）続行せず、停止条件として報告する（例: unborn HEAD で dirty だと stash が作れない。`.auto-flow/<実行ID>/state.json` を作って `status: stopped`・`phase: "0-stash"`・`stop_reason` に理由を書く（stash が作られていればその SHA を `stop_reason` に併記する）。ガード未設置・ブランチ未作成のため変更は作業ツリー（または stash）に残り、報告に状況を書く。この stopped は**再開対象外**（再開手順1の探索から除外）。stash が作られていれば `git stash pop` で復元してから、改めて起動し直す）。
6. ベースブランチ（main、無ければ master）と `base_sha` を記録。
6a. **事前点検（preflight・読み取り専用）**: `gh auth status`、リモート有無（`git remote`）、テスト・ビルドコマンドの有無（package.json scripts / pytest / Makefile 等）、`~/.claude/settings.json` に prompt_token.py のフック登録があるか（読むだけ）、`python3` の有無を確認し、結果を変数で保持する（手順9で state.json の `preflight`＝`{"test_cmd": ..., "warnings": [...]}` に書く）。縮退モードは gh・テストコマンドのみ。点検では停止しない。直せないものは開始宣言（手順12）の1行目に「⚠️ PR止め見込み: Gx（理由）」と予告する。
7. `python3 ~/.claude/skills/auto-flow/hooks/install_guards.py install --repo . --session "${CLAUDE_SESSION_ID}" --run-id <実行ID>` を実行する（JSON 1行。手順9で `guard.json` に保存）。ok:false でも authorized:false でも続行する（いずれも G8 不合格 → PR 止め）。
8. `git switch -c auto-flow/<slug> <base>`（分岐元を明示）で作業ブランチを作る。
9. `.auto-flow/<実行ID>/` を作り、state.json（`status: running`、`guard`、`auth_id`＝JSON の auth_id または null、`orig_branch`・`orig_head`・`stash_ref`・`degraded`（手順2・5 で得た値。縮退時は `degraded: true` と各 null（`base_branch`・`base_sha`・`work_branch` も null）・`guard.json` は作らない）、`preflight`（手順6a の結果）、`started_at` と `updated_at`＝**install 実行後**に `date -u +%Y-%m-%dT%H:%M:%SZ` で得た値。この1形式に固定）と `guard.json` を書く。
10. **引き継ぎ探索**（`--fresh` なら省略して `handoff: null`）: consultant-mode・plan-creator が保存した採用案・計画書を探す。形式と repo-key の算出方法は `~/.claude/skills/consultant-mode/references/handoff_format.md` に従う。
    1. `~/.claude/handoff/<repo-key>/*.md` の frontmatter を読み、`status: adopted` かつ `created_at` が14日以内のものを候補にする（`--handoff` 指定時はそのファイルだけ）。ディレクトリが無ければ候補なし。
    2. 候補ごとに、`topic` と本文が課題文と同じ話題かを判定する。課題文が「推奨案で」「さっきの案を」のように内容を省いていても、候補が1件に絞れれば一致とみなす。
    3. 一致した候補から1件選ぶ: `kind: plan` を `design` より優先し、同じ kind なら `created_at` が新しい方。plan の `design_ref` が指す design も一致候補にあれば、その design は選ばない（plan に含まれる）。上位2件が別の話題で優劣を付けられなければ、引き継がない（質問はしない）。
    4. 選んだファイルを `.auto-flow/<ID>/handoff.md` にコピーし、元ファイルの frontmatter を `status: consumed`・`consumed_by: <実行ID>` に書き換える（他の行は変えない。二重利用を防ぐ）。plan が `design_ref` を持つ場合は、その design も同様に consumed にする。
    5. state.json の `handoff` に `{"file", "kind", "base_sha", "verdict": null}` を記録する。候補なし・不一致なら `handoff: null`（従来どおりの [2] 検討）。
11. 規模判定: 引き継ぎありなら常に `normal`。それ以外は「1文で説明でき、変更見込みが3ファイル以内かつ新規設計判断を含まない」なら `size: small`（[2][3] を省略し、[4] に課題文を直接渡す）。それ以外は `normal`。
12. 開始宣言（検討のモデルは確定できるので根拠付き。計画は [3] 直前に別途宣言。🛡 ガード: config|shim|未設置 を1語、認可: あり|なし（PR 止め）を添える）:
> 🚀 auto-flow 開始: [課題] ／ 規模: [small(短縮ルート)|normal] ／ フェーズ: [調査→]検討→計画→実装→レビュー→チェック&push→ゲート（完全自律・停止条件のみ停止） ／ 🛡 ガード: [config|shim|未設置] ／ 認可: [あり|なし（PR 止め）]
> 📥 引き継ぎ: [なし|design|plan]（<ファイル名> ／ 保存時の base から N コミット進行 ／ 採用発話: 「<adoption_quote>」）
> 🧠 モデル選択: 検討=[opus（通常）|検証 sonnet|検証 opus]（根拠: 引き継ぎの有無・オーバーライド）。計画のモデルは検討完了後に判定する（plan 引き継ぎ時は計画省略）。

`N` は `git rev-list --count <handoff の base_sha>..<base_sha>`（base_sha が null・不明なら「不明」）。
