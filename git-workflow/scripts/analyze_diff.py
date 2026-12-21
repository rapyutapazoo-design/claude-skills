#!/usr/bin/env python3
"""
Git差分を分析してClaudeが解釈しやすい構造化JSONを出力するスクリプト。

使い方:
  python .claude/skills/git-workflow/scripts/analyze_diff.py

出力:
  {
    "status": "ok",
    "branch": "main",
    "last_commit": "abc1234 feat: ...",
    "changed_files": [...],
    "file_count": 3,
    "stats": { "working_tree": "...", "staged": "..." },
    "diff": "..."
  }
"""
import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

MAX_DIFF_LINES = 600  # 長すぎる差分は切り詰める


def run_git(args: list[str], strip: bool = True) -> tuple[str, int]:
    """gitコマンドを実行して (stdout, returncode) を返す。

    strip=False のときは stdout をそのまま返す（porcelain 出力の先頭の空白を守るため）。
    """
    result = subprocess.run(
        ["git"] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (result.stdout.strip() if strip else result.stdout), result.returncode


def parse_porcelain_z(raw: str) -> list[dict]:
    """`git status --porcelain=v1 -z` の出力を解析して変更ファイルの一覧を返す。

    各エントリは `XY path`。X または Y が R/C のときは次のフィールド（元のパス）を読み飛ばす
    （-z では新しいパスが先に来る）。パスには strip をかけない。
    """
    fields = raw.split("\0")
    files = []
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if not entry:
            continue
        staged_status = entry[0]
        unstaged_status = entry[1]
        filename = entry[3:]
        if staged_status in ("R", "C") or unstaged_status in ("R", "C"):
            i += 1  # 元のパスを読み飛ばす
        files.append({
            "path": filename,
            "staged": staged_status.strip() or None,
            "unstaged": unstaged_status.strip() or None,
            "extension": Path(filename).suffix.lstrip(".") or "none",
        })
    return files


def get_changed_files() -> list[dict]:
    """変更ファイルの一覧と状態を取得する。"""
    output, _ = run_git(["status", "--porcelain=v1", "-z"], strip=False)
    return parse_porcelain_z(output)


def get_diff_content(max_lines: int = MAX_DIFF_LINES) -> str:
    """差分の内容を取得する（大きすぎる場合は切り詰める）。"""
    # まずHEADとの差分を試みる（コミット済みがある場合）
    diff, rc = run_git(["diff", "HEAD"])
    if rc != 0 or not diff:
        # HEADがない（初回コミット前）場合はステージ済み差分を取得
        diff, _ = run_git(["diff", "--staged"])
    if not diff:
        # ステージされていない変更のみ
        diff, _ = run_git(["diff"])

    lines = diff.splitlines()
    if len(lines) > max_lines:
        truncated = "\n".join(lines[:max_lines])
        return truncated + f"\n\n... (残り {len(lines) - max_lines} 行は省略されました)"
    return diff


def main():
    # gitリポジトリかどうか確認
    _, rc = run_git(["rev-parse", "--is-inside-work-tree"])
    if rc != 0:
        print(json.dumps({
            "status": "error",
            "message": "Gitリポジトリが見つかりません。`git init` でリポジトリを初期化してください。"
        }, ensure_ascii=False, indent=2))
        sys.exit(1)

    try:
        files = get_changed_files()
        diff_content = get_diff_content()

        branch, _ = run_git(["branch", "--show-current"])
        last_commit, rc = run_git(["log", "--oneline", "-1"])
        if rc != 0:
            last_commit = "(まだコミットがありません)"

        stat_working, _ = run_git(["diff", "HEAD", "--stat"])
        stat_staged, _ = run_git(["diff", "--staged", "--stat"])

        output = {
            "status": "ok",
            "branch": branch or "（ブランチ名なし）",
            "last_commit": last_commit,
            "changed_files": files,
            "file_count": len(files),
            "stats": {
                "working_tree": stat_working or "（変更なし）",
                "staged": stat_staged or "（ステージなし）",
            },
            "diff": diff_content or "（差分なし）",
        }
    except Exception as e:
        output = {
            "status": "error",
            "message": str(e),
        }

    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
