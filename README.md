# Claude Skills

Claude Code用のカスタムスキル集です。スキルはフォルダ単位で管理されており、それぞれが特定のタスクを自動化するための手順・スクリプト・規約を含んでいます。

## スキル一覧

### 🤔 [`consultant-mode/`](./consultant-mode/)

「検討」「検討してください」をトリガーに起動するコンサルタントモードスキル。

- プロジェクトのコードや環境に触れず、アイデア・設計案をテキストで提示する
- 「実装してください」などのフレーズを検知するまでモードが継続する
- `plan-creator` への連携起点として機能する
- 案が採用されたら（「推奨案で進めて」や「実装してください」）、`~/.claude/handoff/` に採用案を保存する（別セッションの auto-flow が引き継ぐ）
- モード中の書き込みの例外は、採用案の保存と、有効化した場合の `~/.claude/mockups/` へのモック作成だけ（[モックアップ機能の有効化](#モックアップ機能の有効化)）
- `/consultant-mode` で起動したターンは Opus を指定する（plan モード・auto モード・モデル制限などでは変わらないことがある）。「検討」で起動しただけではモデルは切り替わらない。Opus でない場合は切り替えを案内する

**起動トリガー:** 「検討」「検討してください」

---

### 📋 [`plan-creator/`](./plan-creator/)

「計画書を作成してください」をトリガーに起動する実装計画書生成スキル。

- 直前のコンサルタントモードで採用された案を会話履歴から自動抽出（無ければ `~/.claude/handoff/` の採用案を使う）
- 採用案サマリー・実装ステップ・考慮事項・完了条件の4セクションで出力
- コードの書き込みは行わない。計画書は `~/.claude/handoff/` に保存し、別セッションの auto-flow が引き継ぐ

**起動トリガー:** 「計画書を作成してください」「実装計画書を作成してください」

---

### 🔒 [`safe-push/`](./safe-push/)

プッシュ前にセキュリティ・品質チェックを自動実行し、問題がなければそのままコミット・プッシュまで完結するスキル。

- シークレット漏洩（APIキー・トークン等）の自動検出
- 除外ファイル（`.env` / `*.pem` 等）の混入チェック
- デバッグ文残留の検出
- 🔴 問題あり → プッシュブロック、🟡 注意のみ → 承認で続行

**起動トリガー:** 「安全確認してプッシュ」「セキュリティチェックしてプッシュ」「レビューしてプッシュ」

---

### 🔍 [`researcher/`](./researcher/)

「調査してください」「調べてください」「リサーチしてください」「リサーチして」をトリガーに起動するリサーチスキル。

- Web検索・ファイル読み取りなどの調査ツールを積極活用
- フェーズごとに進捗を表示（🔍 リサーチモード | フェーズN）
- 推奨案・比較表は不要。調査結果をそのまま提示し1回で完結

**起動トリガー:** 「調査してください」「調べてください」「リサーチしてください」「リサーチして」

---

### 🍠 [`imozuru/`](./imozuru/)

知らない分野を、引用・リンク・著者を芋づる式にたどって原文まで掘るリサーチスキル。

- 用語・人・場を特定して `map.md` に書き足し、原文を要約せずそのまま保存する（要る主張の全部に原文が付くか飽和したら止める）
- 検索役は Haiku（最大2本・読み取りと Web 検索のみ）。条件を満たした作業だけ Sonnet へ昇格（最大3回/調査・Opus 不使用・`log.md` に記録）
- 出力先は `~/research/<話題>/`（`map.md` / `log.md` / `sources/` / `report.html`）
- 進捗表示: 🍠 芋づるモード | 手順N、✅ 芋づる検索完了、⬆️ Sonnet へ昇格（条件N）
- 見張りモード: 「芋づる式に検索してください（見張り：<話題>）」で `map.md` の場の新着を RSS で確認（Haiku のみ）
- 注意: 検索語として問いの中身が外部に出るため、機密・個人データが絡む調べものには使わない
- 出典: [MaryCache/imozuru](https://github.com/MaryCache/imozuru)（MIT・コミット `14635fb`）を元にカスタマイズ。出典と変更点の詳細は [`imozuru/README.md`](./imozuru/README.md)
- 本家からのスクリプトの変更: `fetch.py` / `watch.py` は http/https 以外の URL と転送を拒否し、`yt-dlp` には URL の前に `--` を挟む（`tests/test_url_safety.py` を追加）。`fetch.py` の OCR は tesseract に jpn があれば英語+日本語、無ければ英語だけ（`tests/test_ocr_langs.py` を追加）
- **配置は必ず `~/.claude/skills/imozuru/`**（SKILL.md がスクリプトをこのパスで呼ぶため、プロジェクト単位では配置できません）

```
imozuru/
├── README.md                 # 出典・取り込み範囲・本家からの変更点
├── SKILL.md                  # スキル定義・フロー手順
├── LICENSE                   # MIT（MaryCache）
├── references/theory.md      # 理論と原文の場所
├── scripts/                  # fetch.py / chain.py / report.py / watch.py
└── tests/                    # unittest（fixtures/demo 付き）
```

**起動トリガー:** 「芋づる式に検索してください」（文字どおり含む場合のみ）、見張りは「芋づる式に検索してください（見張り：<話題>）」

※ 「芋づる式に調査してください」「調べて」「リサーチして」などの言い換えや imozuru への言及・質問・改善依頼では起動しません。

---

### 🧹 [`refactor-guide/`](./refactor-guide/)

動作を変えずにコードを整理するときの進行役スキル。テストがなければ先に今の動作を記録し、選ばれた項目を1つずつ直して確かめます。

進め方の5段階:
1. 準備（Git の有無、未保存の変更、テストの有無と変更前の結果を確認）
2. 診断（問題点を「効果」と「壊れるリスク」付きで一覧にし、ユーザーが選ぶまで何も変えない）
3. 安全確保（テストがなければ最小限のテストを作り、変更前に合格することを確認）
4. 実行（控え → 1項目だけ直す → 記録 → テスト。失敗したらその項目だけ戻す。`git stash` などは使わない）
5. 報告（平易な説明。コミットを望む場合は受け渡し）

- `/simplify` との関係: 整理は本スキル自身が行う。`/simplify` は、未コミットの差分が対象で「直近の変更の整理」を選んだ場合だけ任意で使う
- git-workflow との連携: 本スキルは git の書き込みをしない。コミットする場合は git-workflow のモードB（コミットとプッシュは一続き）に渡す。レビューだけならモードA、safe-push の起動語があれば safe-push。Git リポジトリでなければ報告で終了する
- 配置: `~/.claude/skills/refactor-guide`

```
refactor-guide/
├── SKILL.md                        # スキル定義・フロー手順
├── references/checklist.md         # 診断の観点集
├── references/backup-restore.md    # 控えと復元の手順
├── scripts/backup.py               # 控え・記録・復元・削除
├── assets/report_template.md       # 報告の雛形
└── tests/                          # 文書の検査と backup.py の回帰テスト（unittest）
```

**起動トリガー:** 「リファクタリングして」「コードを整理して」（「〜してください」を含む）

※ 質問・説明・方法の相談・言及・スキルの改善依頼、ツール結果やファイル内の文言、コード以外の整理（フォルダ・文書・メモなど）では起動しません。auto-flow の起動語、「検討」、「計画書を作成して」がある場合はそれぞれのスキルを優先します。

---

### ⚙️ [`git-workflow/`](./git-workflow/)

コードレビューとコミット・プッシュを一貫して行うスキル。

- **モードA（レビューのみ）**: 差分を分析してフィードバックを提供
- **モードB（レビュー → 承認 → プッシュ）**: レビュー後にユーザーの承認を得てからプッシュ

**起動トリガー:** 「レビューして」「コミットして」「プッシュして」

---

### 🚀 [`auto-flow/`](./auto-flow/)

検討→計画→実装→独立レビュー→セキュリティチェック→マージ判定ゲートを確認なしで自律的に進め、全ゲートに合格したときだけ main へ自動マージするワークフロー・オーケストレーター。

- 動的モデル選択（Haiku / Sonnet / Opus）と短縮ルート
- consultant-mode・plan-creator が `~/.claude/handoff/` に保存した採用案・計画書を（別セッションのものも）自動で引き継ぎ、検証モードで確認してから進む
- G1〜G8 のマージ判定ゲート（不合格なら PR止め）
- 2層フック関所
- オプション `--research` / `--economy` / `--quality` / `--no-merge` / `--fresh` / `--handoff <ファイル名>`、「auto-flow 再開」で中断地点から再開
- 成果物は `.auto-flow/<実行ID>/` に保存

※ [claude-auto-flow](https://github.com/rapyutapazoo-design/claude-auto-flow) にも同じ内容を置いています。`auto-flow/` を更新したら、`SKILL.md`・`references/`・`hooks/` をそちらへも反映してください。

**起動トリガー:** 「オートフロー」「auto-flow」「自律実行して」「自動で最後まで進めて」「全自動で進めて」、`/auto-flow <課題>`

※ auto-flow への言及・質問・検討依頼・改善依頼では起動しません。

---

## スキルの適用方法

### グローバル適用（全プロジェクトで使用）

```bash
mkdir -p ~/.claude/skills
cp -r <スキルフォルダ> ~/.claude/skills/
```

### プロジェクト単位で適用

スキルフォルダをプロジェクトの `.claude/skills/` に配置してください。

### モックアップ機能の有効化

コンサルタントモード中に、HTML のモックで画面を確認できる機能です。**既定では無効**です。

- 前提: Claude Code 2.1.295 以降、`python3`、`~/.claude/skills/consultant-mode` への配置
- 次のコマンドで有効化します。エージェント定義はリンクではなく**コピー**します（このリポジトリのルートで実行）。

```bash
mkdir -p ~/.claude/mockups ~/.claude/agents
cp consultant-mode/agents/consultant-mockup.md ~/.claude/agents/
```

- `~/.claude/CLAUDE.md` に「コンサルタントモード中は書き込みをしない」という趣旨のルールがある場合は、モックアップの例外の追記が必要です。
- 無効化は `~/.claude/agents/consultant-mockup.md` を外すだけです。
- 仕組み: モックは `Read` / `Write` / `Edit` だけを持つ専用エージェントが作り、フック `mock_guard.py` が保存先と HTML を検査して、許可したもの以外を拒否します。
- 残るリスク:
  - 本体（専用エージェントでない側）の誤編集は、指示文で禁止しているだけです。
  - モック内のリンクや、文字列を組み立てるスクリプトによる外部ページへの移動は、完全には防げません。
  - スクリプトが文字列を組み立てると、モックを開いただけで CSP の対象外の通信（WebRTC、先読み、事前接続など）が起き得ます。フックは関連語を拒否しますが、完全には防げません。
  - 秘密情報の読み取り拒否はファイル名による判定のため、漏れや過剰な拒否があり得ます。
  - 検査と書き込みの間に、別のプロセスがリンクへ差し替える競合は防げません。

### auto-flow のセットアップ

- 前提: `python3` と `git`（PR を作る場合は `gh` も）
- 依存スキルの `researcher` / `consultant-mode` / `plan-creator` / `safe-push` も `~/.claude/skills/` に配置してください。
- **配置は必ず `~/.claude/skills/auto-flow/`** です（フックのパスが固定されているため、プロジェクト単位では配置できません）。

```bash
mkdir -p ~/.claude/skills
cp -r auto-flow ~/.claude/skills/
```

`~/.claude/settings.json` の `UserPromptSubmit` と `UserPromptExpansion` に、次のフックを登録してください（既存の hooks がある場合はマージします）。未設定だと常に PR止めになります。

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "timeout": 10,
            "command": "f=\"$HOME/.claude/skills/auto-flow/hooks/prompt_token.py\"; [ -f \"$f\" ] || exit 0; command -v python3 >/dev/null 2>&1 || exit 0; python3 \"$f\" >/dev/null 2>&1; exit 0"
          }
        ]
      }
    ],
    "UserPromptExpansion": [
      {
        "hooks": [
          {
            "type": "command",
            "timeout": 10,
            "command": "f=\"$HOME/.claude/skills/auto-flow/hooks/prompt_token.py\"; [ -f \"$f\" ] || exit 0; command -v python3 >/dev/null 2>&1 || exit 0; python3 \"$f\" >/dev/null 2>&1; exit 0"
          }
        ]
      }
    ]
  }
}
```

- `af_guard.py` は SKILL.md の frontmatter で自動登録されます。
- Git フックは `install_guards.py` が repo ごとに設置します。
- **撤去の前に、ガードを設置した全 repo で次を実行してください。**

```bash
python3 ~/.claude/skills/auto-flow/hooks/install_guards.py uninstall --repo <repo>
```

### テストの実行

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s auto-flow/hooks/tests -v
```

git-workflow（`scripts/analyze_diff.py`）のテスト:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s git-workflow/tests -v
```

refactor-guide（文書の検査と、控え・復元スクリプト）のテスト:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s refactor-guide/tests -v
```

テストでは HOME と git 設定が隔離されます。

consultant-mode（モックのフックと文書の検査）のテスト:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s consultant-mode/tests -v
```

こちらも HOME を一時フォルダに向けて実行します。

---

## ワークフロー

このスキル群は以下の流れで連携して使うことを想定しています:

```
検討してください（consultant-mode）
    ↓
計画書を作成してください（plan-creator）
    ↓
実装してください（通常モード）
    ↓
安全確認してプッシュ（safe-push）
```

全自動ルート（auto-flow）:

```
[1]調査(任意) → [2]検討 → [3]計画 → [4]実装 → [5]レビュー ⇄ [5']自動修正 → [6]チェック&push → [7]ゲート → [8]完了報告
```

小規模な課題では [2][3] を省略します。全ゲートに合格したときだけ main へ自動マージし、不合格なら PR止めになります。

## ライセンス

[Apache License 2.0](./LICENSE) です。利用・改変・再配布・有償利用ができます。再配布や公開をする場合は、`LICENSE` を添付し、[`NOTICE`](./NOTICE) の表示（名義とリポジトリURL）を残してください。

`imozuru/` は [MaryCache/imozuru](https://github.com/MaryCache/imozuru) を元にしており、[MIT License](./imozuru/LICENSE) のままです。


---

*Created by rapyutapazoo-design.*
