"""必須チェック: 表記揺れの正規化 / 重複登録の回避 / 既存グループの確認。

結果は辞書（JSON にできる形）で返します。自動型A・B、対話型のすべてがこの結果を使います。
"""
from __future__ import annotations

import difflib
import re
from typing import Any

from . import git_ops, normalize
from .config import Config
from .databricks_client import DatabricksClient

_USER_NAME_RE = re.compile(r'user_name\s*=\s*"([^"]+)"')


def emails_in_repo(cfg: Config) -> dict[str, str]:
    """terraform/*.tf に既に書かれている user_name -> ファイル名。"""
    found: dict[str, str] = {}
    if not cfg.terraform_dir.exists():
        return found
    for tf in sorted(cfg.terraform_dir.glob("*.tf")):
        for m in _USER_NAME_RE.finditer(tf.read_text(encoding="utf-8")):
            found[m.group(1).lower()] = tf.name
    return found


def _match_group(wanted: str, existing: list[str]) -> tuple[str | None, str | None]:
    """(一致したグループ名, 警告) を返す。一致しなければ (None, None)。"""
    if wanted in existing:
        return wanted, None
    key = lambda s: re.sub(r"[\s_\-]+", "", s.lower())  # noqa: E731
    loose = [g for g in existing if key(g) == key(wanted)]
    if len(loose) == 1:
        return loose[0], f"グループ「{wanted}」を既存の「{loose[0]}」として扱いました（大文字小文字・空白・記号の違い）"
    return None, None


def validate(fields: dict[str, Any], cfg: Config, dbx: DatabricksClient | None = None) -> dict[str, Any]:
    dbx = dbx or DatabricksClient(cfg)
    errors: list[dict[str, str]] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    def err(code: str, msg: str) -> None:
        errors.append({"code": code, "message": msg})

    issue_key = fields.get("issue_key", "")

    # 1) 名前
    name = normalize.normalize_name(fields.get("name", ""))
    if not name:
        err("name_missing", f"カスタム属性「{cfg.field_name}」が空です")

    # 2) メールアドレス（表記揺れ）
    email, changes = normalize.normalize_email(fields.get("email", ""))
    if not email:
        err("email_missing", f"カスタム属性「{cfg.field_email}」が空です")
        checks["email_format"] = "fail"
    elif not normalize.is_valid_email(email):
        err("email_invalid", f"メールアドレスの形式が正しくありません: {email!r}")
        checks["email_format"] = "fail"
    else:
        checks["email_format"] = "pass"
        if changes:
            warnings.append(f"メールアドレスを正規化しました（{'、'.join(changes)}）: {fields.get('email')!r} -> {email!r}")
        if cfg.allowed_email_domains:
            domain = email.split("@", 1)[1]
            if domain in cfg.allowed_email_domains:
                checks["email_domain"] = "pass"
            else:
                checks["email_domain"] = "fail"
                err("email_domain_not_allowed", f"許可されていないドメインです: {domain}（許可: {', '.join(cfg.allowed_email_domains)}）")

    # 3) 重複登録の回避（リポジトリ / Databricks / ブランチ）
    if checks.get("email_format") == "pass":
        in_repo = emails_in_repo(cfg)
        if email in in_repo:
            checks["duplicate_repo"] = "fail"
            err("duplicate_in_repo", f"{email} は既に {cfg.terraform_dir.name}/{in_repo[email]} に定義されています")
        else:
            checks["duplicate_repo"] = "pass"
        try:
            if dbx.user_exists(email):
                checks["duplicate_databricks"] = "fail"
                err("duplicate_in_databricks", f"{email} は Databricks に既に存在します")
            else:
                checks["duplicate_databricks"] = "pass" if not dbx.mock else "pass(mock)"
        except Exception as e:  # noqa: BLE001
            checks["duplicate_databricks"] = "error"
            err("databricks_unreachable", f"Databricks のユーザー確認に失敗しました: {e}")

    branch = git_ops.branch_name(issue_key) if issue_key else ""
    if branch:
        exists = git_ops.remote_branch_exists(branch, cfg)
        if exists is True:
            checks["branch_free"] = "fail"
            err("branch_exists", f"ブランチ {branch} が既にリモートにあります（同じ課題を二重に処理していませんか）")
        else:
            checks["branch_free"] = "pass" if exists is False else "skip(no remote)"

    # 4) 既存グループの確認
    raw_groups = normalize.split_groups(fields.get("groups", []) or [])
    groups: list[str] = []
    if not raw_groups:
        err("group_missing", f"カスタム属性「{cfg.field_group}」が空です")
        checks["groups_exist"] = "fail"
    else:
        try:
            existing = dbx.list_group_names()
            missing = []
            for g in raw_groups:
                hit, warn = _match_group(g, existing)
                if hit:
                    if hit not in groups:
                        groups.append(hit)
                    if warn:
                        warnings.append(warn)
                else:
                    missing.append(g)
                    sugg = difflib.get_close_matches(g, existing, n=3, cutoff=0.5)
                    hint = f"（候補: {', '.join(sugg)}）" if sugg else ""
                    err("group_not_found", f"グループ「{g}」は Databricks に存在しません{hint}")
            checks["groups_exist"] = "fail" if missing else ("pass" if not dbx.mock else "pass(mock)")
        except Exception as e:  # noqa: BLE001
            checks["groups_exist"] = "error"
            err("databricks_unreachable", f"Databricks のグループ確認に失敗しました: {e}")

    return {
        "issue_key": issue_key,
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
        "input": {"name": fields.get("name", ""), "email": fields.get("email", ""), "groups": fields.get("groups", [])},
        "normalized": {"name": name, "email": email, "groups": groups},
        "branch": branch,
        "mock_databricks": dbx.mock,
    }
