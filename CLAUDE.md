# Claude への指示書 — git-workflow スキル

このフォルダ（`claude skills/`）にはClaude用のスキルが格納されています。

---

## ⚠️ Git 書き込み操作のルール（最重要）

このプロジェクトおよびスキルを使用する際、**`git commit`・`git push` などの書き込み操作は `git-workflow` スキルのフロー経由でのみ実行すること。**

スキル外からの直接実行は禁止:

```
git add
git commit
git push
git push --force
git merge
git rebase
git reset --hard
gh pr create
```

※ auto-flow 実行中は [6] safe-push と [7] ゲート合格後のマージ（ガード付き）も正規経路。

読み取り専用のgit操作は制限なし（`git status`、`git log`、`git diff` など）。

ユーザーが直接実行を求めた場合は、`/git-workflow` を使うよう案内すること。

---

## スキル一覧

### researcher

**場所**: `researcher/`

「調査してください」「調べてください」「リサーチしてください」「リサーチして」をトリガーに起動するリサーチスキル。Web検索・ファイル読み取りを積極的に使い、情報収集結果をそのまま提示する。推奨案・Pros/Consは不要。1回のリクエストで完結。

```
researcher/
└── SKILL.md    # スキル定義・フロー手順
```

---

### safe-push

**場所**: `safe-push/`

「安全確認してプッシュ」「セキュリティチェックしてプッシュ」などをトリガーに起動するセキュリティレビュー付きプッシュスキル。シークレット漏洩・除外ファイル混入・デバッグ文残留を自動検出し、問題がなければそのままコミット・プッシュまで完結する。

```
safe-push/
├── SKILL.md                          # スキル定義・フロー手順
├── references/security_rules.md     # セキュリティチェックルール定義
├── scripts/check_secrets.py         # シークレット・除外ファイル自動検出スクリプト
└── assets/review_template.md        # レビュー結果の出力テンプレート
```

---

### consultant-mode

**場所**: `consultant-mode/`

「検討」「検討してください」をトリガーに起動するコンサルタントモードスキル。プロジェクトのコードや環境に触れず、アイデア・設計案をテキストで提示する。「実装してください」などのフレーズを検知するまでモードが継続する。案が採用されたら `~/.claude/handoff/` に採用案を保存し、別セッションの auto-flow が引き継げるようにする。モード中の書き込みの例外はこの保存と、専用エージェント `consultant-mockup` を有効化した場合の `~/.claude/mockups/` へのモック作成だけ。

```
consultant-mode/
├── SKILL.md                              # スキル定義・フロー手順
├── references/release_triggers.md       # モード解除トリガーのフレーズリスト
├── references/adoption_triggers.md      # 採用案を保存するトリガーのフレーズリスト
├── references/handoff_format.md         # 引き継ぎファイルの共通形式（auto-flow・plan-creator も参照）
├── references/mockup_rules.md           # モックアップ確認の手順とルール
├── agents/consultant-mockup.md          # モック専用エージェント定義（有効化時にコピー）
├── hooks/mock_guard.py                  # 保存先と HTML を検査する PreToolUse フック
└── tests/                               # フックと文書の検査（unittest）
```

---

### plan-creator

**場所**: `plan-creator/`

「計画書を作成してください」をトリガーに起動する実装計画書生成スキル。直前のコンサルタントモードで採用された案を会話履歴（無ければ `~/.claude/handoff/`）から自動抽出し、実装計画書をテキストで生成する。コードの書き込みは行わない。計画書は `~/.claude/handoff/` に保存し、別セッションの auto-flow が引き継ぐ。

```
plan-creator/
└── SKILL.md                              # スキル定義・フロー手順
```

---

### imozuru

**場所**: `imozuru/`

「芋づる式に検索してください」がユーザーの発話に文字どおり含まれる場合のみ起動するリサーチスキル（言い換え・言及・改善依頼では起動しない）。引用・リンク・著者を芋づる式にたどり、原文を要約せず `~/research/<話題>/` に保存する。検索役は Haiku（最大2本）、条件を満たす作業のみ Sonnet へ昇格（最大3回/調査、Opus 不使用、`log.md` に記録）。「（見張り：<話題>）」付きで watch モード（Haiku のみ）。機密・個人データが絡む調べものには使わない（検索語が外部に出る）。出典: [MaryCache/imozuru](https://github.com/MaryCache/imozuru)（MIT、コミット `14635fb`）をカスタマイズ。詳細は `imozuru/README.md`。

```
imozuru/
├── README.md                 # 出典・取り込み範囲・本家からの変更点
├── SKILL.md                  # スキル定義・フロー手順
├── LICENSE                   # MIT（MaryCache）
├── references/theory.md      # 理論と原文の場所
├── scripts/                  # fetch.py / chain.py / report.py / watch.py
└── tests/                    # unittest（fixtures/demo 付き）
```

---

### refactor-guide

**場所**: `refactor-guide/`

「リファクタリングして」「コードを整理して」をトリガーに起動する、動作を変えないコード整理の進行役スキル（質問・相談・言及やコード以外の整理では起動しない。auto-flow の起動語、「検討」、「計画書を作成して」がある場合はそちらを優先）。診断して番号付き一覧を出し、選ばれた項目を控えを取りながら1つずつ直してテストする。git の書き込みはせず、コミットは git-workflow に渡す。

```
refactor-guide/
├── SKILL.md                        # スキル定義・フロー手順
├── references/checklist.md         # 診断の観点集
├── references/backup-restore.md    # 控えと復元の手順
├── scripts/backup.py               # 控え・記録・復元・削除
├── assets/report_template.md       # 報告の雛形
└── tests/                          # 文書の検査と backup.py の回帰テスト（unittest）
```

---

### git-workflow

**場所**: `git-workflow/`

コードレビューとコミット・プッシュを一貫して行うスキル。

- **レビューのみ**: 「レビューして」「変更を確認して」などで自動起動
- **レビュー → 承認 → プッシュ**: 「コミットして」「プッシュして」などで自動起動。必ずレビューを先に実施し、ユーザーの承認を得てからプッシュを実行する

```
git-workflow/
├── SKILL.md                        # スキル定義・フロー手順
├── scripts/analyze_diff.py         # git diff を構造化JSONで出力
├── tests/test_analyze_diff.py      # analyze_diff.py の回帰テスト（unittest）
├── references/coding_standards.md  # プロジェクトのコーディング規約
└── assets/review_template.md       # レビュー結果の出力テンプレート
```

---

### auto-flow

**場所**: `auto-flow/`

「オートフロー」「auto-flow」「自律実行して」などをトリガーに起動するワークフロー・オーケストレーター。検討→計画→実装→独立レビュー→セキュリティチェック→マージ判定ゲートを確認なしで自律進行し、全ゲート合格時のみ main へ自動マージする。不合格なら PR止め。`~/.claude/handoff/` の採用案・計画書を自動で引き継ぎ、検証モードで確認してから進む。モデルは Haiku / Sonnet / Opus のみ（Fable は使わない）。

```
auto-flow/
├── SKILL.md                  # スキル定義・フロー手順（本体。場面ごとに references/ を Read する段階読み込み）
├── references/               # 本体から読まれる詳細（本体と同じ拘束力）
│   ├── startup.md            # [0] 起動の手順1a〜12・起動時の解析
│   ├── prompts.md            # サブエージェント用プロンプト雛形・[8] 報告雛形
│   ├── gate-merge.md         # G7 ベース取り込み・マージ手順の詳細
│   ├── schemas.md            # 成果物表・state.json / gate.json スキーマ
│   ├── recovery.md           # 再開・中止・stash 復元・縮退モード
│   ├── design-notes.md       # 設計上の注記・個別スキルとの関係
│   └── checklist.md          # G7・TTL の手動確認チェックリスト
└── hooks/
    ├── af_common.py          # 共通処理
    ├── af_gate.sh            # Git フックの入口（git_guard.py を呼ぶ）
    ├── af_guard.py           # PreToolUse ガード（frontmatter で登録）
    ├── git_guard.py          # Git フック用ガード
    ├── install_guards.py     # repo ごとのガード設置・撤去
    ├── prompt_token.py       # UserPromptSubmit / UserPromptExpansion 用トークン処理
    └── tests/                # unittest 一式（test_skill_docs.py が SKILL.md と references/ の構造を検証）
```
