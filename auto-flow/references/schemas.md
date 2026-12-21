本ファイルは `SKILL.md` の「成果物」（初めて state.json を書く前・gate.json を書く前）から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

## 出典: SKILL.md 成果物・スキーマ

## 成果物（`.auto-flow/<実行ID>/`）

| ファイル | 内容 |
|---|---|
| `state.json` | 実行状態 |
| `handoff.md` | [0] で引き継いだ採用案・計画書のコピー（引き継ぎ時のみ） |
| `research.md` / `design.md` / `plan.md` / `impl.md` | [1] / [2] / [3] / [4] の出力 |
| `review-1.md`, `review-2.md`, … | [5] の出力（周回ごと） |
| `fix-1.md`, … | [5'] の出力 |
| `test.log` | [7] G2 でオーケストレーターが実行したテスト・ビルドの出力と終了コード |
| `guard.json` | [0] の設置結果（install_guards.py の JSON）と [7] G8 の check 結果 |
| `security.md` | [6] の出力 |
| `gate.json` | [7] の判定 |
| `report.md` | [8] の完了報告 |

各フェーズ終了ごとに書き出し、state.json の `phase` と `updated_at` を更新する。

### state.json スキーマ

| フィールド | 内容 |
|---|---|
| `schema_version` | 2 |
| `run_id` | 実行ID（ディレクトリ名と同一） |
| `status` | running / stopped / completed / failed / aborted（**フックは running の時だけ作動**。aborted は user abort／stale 失効。[0]-1a・中止・再開の対象） |
| `phase` | "0-init" "0-stash"（[0]-5 の stash 失敗 stopped 専用・再開対象外） "1-research" "2-design" "3-plan" "4-impl" "5-review" "5-fix" "6-security" "7-gate" "8-report" |
| `task` / `size` | 課題文 / small または normal |
| `options` | `research`, `economy`, `quality`, `no_merge`, `fresh`（bool） |
| `handoff` | null または `{"file": "<元ファイル名>", "kind": "design\|plan", "base_sha": "<保存時>", "verdict": null\|"ok"\|"revised"\|"rejected"}`（verdict は [2] 検証モードの結果） |
| `base_branch` / `base_sha` / `work_branch` | ベース・作業ブランチ |
| `models` / `retries` | フェーズ名→実使用モデル / フェーズ名→リトライ回数 |
| `review_rounds` | レビュー周回数 |
| `guard` | `{"mode": "config\|shim\|null", "ok": bool}`（[0] の設置結果） |
| `auth_id` | install の auth_id（認可なしは null） |
| `orig_branch` | 起動時のカレントブランチ（stash 復元用。Git なし・detached は null） |
| `orig_head` | 起動時の `git rev-parse -q --verify HEAD`（detached HEAD 復元用。Git なし・コミットなしは null） |
| `stash_ref` | [0]-5 で退避した stash の SHA（退避なし・失敗は null。[8] で復元に成功したら null に戻す） |
| `stash_restored` | [8] の stash 復元に成功したら true（未復元・退避なしは省略または false） |
| `degraded` | Git リポジトリなしの縮退モードなら true（通常は false） |
| `plan_sha256` | [3] 完了時（plan 引き継ぎ時は plan.md 保存・自動補完の完了時）にオーケストレーターが `shasum -a 256 plan.md` で記録した plan.md の SHA-256（small ルートは null。G6 が改ざん検知に使う） |
| `reviewed_head` | [5] レビューと [6] safe-push を通した作業ブランチ HEAD（[6] 完了後にオーケストレーターが `git rev-parse <work_branch>` で記録。G7 のベース取り込み後は取り込みコミットに更新。G3/G4 と再開の照合に使う。[5] 開始時に null にリセット。未記録・縮退モードは null） |
| `stop_reason` | null または文字列。`"stale (TTL 24h)"`・`"user abort"` は固定値 |
| `preflight` | [0]-6a の結果 `{"test_cmd", "warnings"}`（任意） |
| `started_at` / `updated_at` / `resumed_at` | `date -u +%Y-%m-%dT%H:%M:%SZ` 形式（resumed_at は再開時のみ） |

**終了時（完了・停止のいずれでも）は必ず status を running 以外に更新する。** 更新しないと、以後もガードがその repo で main の更新を拒否し続ける。
running は `updated_at` から24時間で自動失効する（`hooks/af_common.py` の `RUN_TTL`）。長時間のフェーズでは各フェーズ終了ごとに `updated_at` を更新する（再開時・[0]-9 も同様）。

### gate.json スキーマ

| フィールド | 内容 |
|---|---|
| `schema_version` | **3** |
| `run_id` / `evaluated_at` | state.json と同じ実行ID / 判定時刻 |
| `base_branch` / `work_branch` | ブランチ名 |
| `head_sha` | 判定時の作業ブランチ HEAD（最後に `git rev-parse <work_branch>` で取得） |
| `checks` | `G1`〜`G8` それぞれ `{"pass": bool, "evidence": "根拠1行"}`（evidence 必須） |
| `passed` | 全 check が pass のときだけ true |
| `decision` | merge / pr |
