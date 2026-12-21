本ファイルは `SKILL.md` の「索引表」（ガードに拒否されたとき・ガード撤去・スキル移動）から読まれる。ここの規則は SKILL.md 本体と同じ拘束力を持つ。本体と食い違う場合は本体の安全規則・ゲート条件を優先し、PR 止め側に倒す。

## 個別スキルとの関係

- 単独トリガー（「検討してください」「調査してください」等）で起動された場合は、本スキルではなく各スキルの通常フロー（承認ゲートあり）に従う。
- auto-flow 内では researcher=[1]（Haiku・任意）／consultant-mode=[2]（質問なし版・handoff 保存なし）／plan-creator=[3]（採用案自動確定・handoff 保存なし）／レビュー=[5]＋[5']／safe-push=[6]（自動承認・作業ブランチのみ push）。git-workflow は使用しない。
- 単独で使った consultant-mode（採用確定時）と plan-creator（計画書出力時）は `~/.claude/handoff/` に保存する。auto-flow は [0] でそれを読む（読み取り・consumed 更新のみ）。形式は `~/.claude/skills/consultant-mode/references/handoff_format.md`。

## 設計上の注記


- **ガードの既知の限界**:
  (i) 層2の拒否語（remote add/set-url/rename/remove・send-pack・`:refs/remotes`・remote URL/upstream 設定変更・`-c` insteadOf）や `--no-verify`・`commit -n`・`-c core.hooksPath`・`hook.auto-flow-guard-<event>.enabled=false` による迂回は層2の文字列判定でのみ防ぐ（best-effort）。
  (ii) Write/Edit ツールでの `.git/config`・`.git/hooks` の直接改変は脅威モデル外（目的は事故防止）。
  (iii) `gh pr merge` のサーバー側マージは層2と gate のみで守る。(iv) 実行中の pack-refs/gc は保護 ref で失敗する（無害）。
  (v) gate.json は自己生成なので改ざん耐性は目的外。スキル frontmatter フック（層2）がサブエージェント内で発火するかは未確認。
  (vi) トークンは起動語の**文字列一致**で発行されるため、起動語を含む言及・検討依頼の直後 10 分以内に Claude が誤起動すると認可される（[0] 原文照合と description が防御）。
  (vii) Claude 自身によるトークン・認可レコードの偽造（直接書き込み・prompt_token.py への偽入力）は脅威モデル外（実行中の書き込みのみ層2で best-effort 拒否）。
  (viii) settings.json のフック未設定・prompt_token.py 不在・session_id 不一致時は常に認可なし＝PR 止め（安全側）。
  (ix) 自動ターン（タスク通知等）の判別は先頭タグでの除外のみ。
- **引き継ぎの既知の限界**: 話題の一致判定はオーケストレーターの判断による（誤引き継ぎは [2] 検証モードの rejected と開始宣言の📥行で検知する。防ぎたいときは `--fresh`）。[0] で consumed にした後、中止（user abort）では元ファイルを adopted に戻す。停止（stopped/failed）では consumed のまま残るので、再実行は「auto-flow 再開」を使う。別の実行で使い直す場合は元ファイルの `status` を手で `adopted` に戻す（`--handoff` では consumed は引き継がれない）。
- **stash 退避の既知の限界**: `git stash push -u` は ignored ファイル（`.gitignore` 対象）を退避しないため、それらは作業ブランチにそのまま残る。復元時の `git stash pop` は戻した後の変更と競合することがあり、その場合 stash は残るので手動で解決する。
- **ガードの撤去**: `python3 ~/.claude/skills/auto-flow/hooks/install_guards.py uninstall --repo .`（非実行時のみ。stale running のみでも可。設置したままでも非実行時は素通り）。**スキルを移動・削除する前に必ず全 repo で uninstall する**（ガード本体が無い場合フックは素通りになり、G8 は check で不合格になる）。
