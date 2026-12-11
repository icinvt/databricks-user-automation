"""コマンドラインの入口。3つの型（対話型・自動型A・自動型B）すべてがこれを呼びます。

使い方（リポジトリ直下で実行）:
  python3 -m scripts.core.run fetch    DBX-12          # 課題からカスタム属性を取り出す
  python3 -m scripts.core.run validate DBX-12          # 必須チェック（失敗なら終了コード 2）
  python3 -m scripts.core.run render   DBX-12          # チェック → terraform/user_*.tf を作成
  python3 -m scripts.core.run pr       DBX-12 [--body-file pr.md]   # ブランチ・push・PR作成
  python3 -m scripts.core.run all      DBX-12          # 自動型A: 上をすべて順番に実行
  python3 -m scripts.core.run comment  DBX-12 --message "..."       # Backlog にコメント

共通オプション:
  --issue-json PATH  Backlog API の代わりに JSON ファイルを読む（テスト用。Backlog へのコメントもしない）
  --dry-run          git/gh コマンドを実行せず表示だけ
  --no-comment       Backlog にコメントしない
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import config, git_ops, render_tf
from .backlog_client import BacklogClient, extract_fields, load_issue_from_file
from .validate import validate

EXIT_OK, EXIT_ERROR, EXIT_INVALID = 0, 1, 2


def _print(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _fields(args, cfg) -> dict[str, Any]:
    issue = load_issue_from_file(args.issue_json) if args.issue_json else BacklogClient(cfg).get_issue(args.issue_key)
    fields = extract_fields(issue, cfg)
    fields["issue_key"] = fields.get("issue_key") or args.issue_key
    return fields


def _comment(args, cfg, text: str) -> None:
    if args.no_comment or args.issue_json:
        print(f"[Backlog コメント（送信せず）]\n{text}", file=sys.stderr)
        return
    BacklogClient(cfg).add_comment(args.issue_key, text)


def _error_comment(result: dict[str, Any]) -> str:
    lines = ["Databricks ユーザー作成を自動処理できませんでした。課題の内容を確認してください。", ""]
    lines += [f"- {e['message']}" for e in result["errors"]]
    return "\n".join(lines)


def default_pr_body(result: dict[str, Any]) -> str:
    n, i = result["normalized"], result["input"]
    rows = "\n".join(f"| {k} | {v} |" for k, v in result["checks"].items())
    warns = "\n".join(f"- {w}" for w in result["warnings"]) or "- なし"
    return f"""## 概要
Backlog {result['issue_key']} の申請にもとづき、Databricks ユーザーを追加します。

| 項目 | 申請の値 | 登録する値 |
| --- | --- | --- |
| 名前 | {i['name']} | {n['name']} |
| メールアドレス | {i['email']} | {n['email']} |
| グループ | {', '.join(i['groups']) if isinstance(i['groups'], list) else i['groups']} | {', '.join(n['groups'])} |

## チェック結果
| チェック | 結果 |
| --- | --- |
{rows}

## 注意事項
{warns}

> このPRはスクリプト（自動型A）が作成しました。マージ前に `terraform plan` の結果を確認してください。
"""


def cmd_fetch(args, cfg) -> int:
    _print(_fields(args, cfg))
    return EXIT_OK


def cmd_validate(args, cfg) -> int:
    result = validate(_fields(args, cfg), cfg)
    _print(result)
    return EXIT_OK if result["ok"] else EXIT_INVALID


def cmd_render(args, cfg) -> int:
    result = validate(_fields(args, cfg), cfg)
    if not result["ok"]:
        _print(result)
        return EXIT_INVALID
    path = render_tf.write(result, cfg)
    result["tf_file"] = str(path.relative_to(config.REPO_ROOT))
    _print(result)
    return EXIT_OK


def cmd_pr(args, cfg) -> int:
    fields = _fields(args, cfg)
    from .normalize import normalize_email

    email, _ = normalize_email(fields["email"])
    path = render_tf.tf_path(email, cfg)
    if not path.exists():
        print(f"{path} がありません。先に render を実行してください。", file=sys.stderr)
        return EXIT_ERROR
    body = open(args.body_file, encoding="utf-8").read() if args.body_file else f"Backlog {args.issue_key} の申請によるユーザー追加"
    url = git_ops.create_pr(args.issue_key, [path], f"Databricksユーザー追加: {email}", body, cfg, dry_run=args.dry_run)
    _comment(args, cfg, f"Databricks ユーザー追加のPRを作成しました。\n{url}")
    _print({"issue_key": args.issue_key, "pr_url": url})
    return EXIT_OK


def cmd_all(args, cfg) -> int:
    fields = _fields(args, cfg)
    result = validate(fields, cfg)
    if not result["ok"]:
        _comment(args, cfg, _error_comment(result))
        _print(result)
        return EXIT_INVALID
    path = render_tf.write(result, cfg)
    url = git_ops.create_pr(
        args.issue_key, [path], f"Databricksユーザー追加: {result['normalized']['email']}",
        default_pr_body(result), cfg, dry_run=args.dry_run,
    )
    _comment(args, cfg, f"Databricks ユーザー追加のPRを作成しました。\n{url}")
    result.update({"tf_file": str(path.relative_to(config.REPO_ROOT)), "pr_url": url})
    _print(result)
    return EXIT_OK


def cmd_comment(args, cfg) -> int:
    _comment(args, cfg, args.message)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m scripts.core.run", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["fetch", "validate", "render", "pr", "all", "comment"])
    p.add_argument("issue_key", help="Backlog の課題キー（例: DBX-12）")
    p.add_argument("--issue-json")
    p.add_argument("--body-file")
    p.add_argument("--message")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-comment", action="store_true")
    args = p.parse_args(argv)
    args.issue_key = args.issue_key.strip().upper()
    if args.command == "comment" and not args.message:
        p.error("comment には --message が必要です")

    cfg = config.load()
    handler = {"fetch": cmd_fetch, "validate": cmd_validate, "render": cmd_render,
               "pr": cmd_pr, "all": cmd_all, "comment": cmd_comment}[args.command]
    try:
        return handler(args, cfg)
    except Exception as e:  # noqa: BLE001
        print(f"エラー: {e}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
