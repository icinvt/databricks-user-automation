"""検証済みの値から Terraform ファイルを作る（テンプレート方式。Claude には書かせない）。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import Config
from .normalize import slug


def _hcl_str(value: str) -> str:
    # json.dumps は " や \ を正しくエスケープし、HCL の文字列としても有効
    return json.dumps(value, ensure_ascii=False)


def tf_path(email: str, cfg: Config) -> Path:
    return cfg.terraform_dir / f"user_{slug(email)}.tf"


def render(result: dict[str, Any]) -> str:
    if not result.get("ok"):
        raise ValueError("検証に失敗した結果からはコードを作れません")
    n = result["normalized"]
    u = f"u_{slug(n['email'])}"
    lines = [
        f"# Backlog {result['issue_key']} から自動生成（手で編集しないこと）",
        f'resource "databricks_user" "{u}" {{',
        f"  user_name    = {_hcl_str(n['email'])}",
        f"  display_name = {_hcl_str(n['name'])}",
        "}",
    ]
    for g in n["groups"]:
        gid = f"{u}__{slug(g)}"
        lines += [
            "",
            f'data "databricks_group" "{gid}" {{',
            f"  display_name = {_hcl_str(g)}",
            "}",
            "",
            f'resource "databricks_group_member" "{gid}" {{',
            f"  group_id  = data.databricks_group.{gid}.id",
            f"  member_id = databricks_user.{u}.id",
            "}",
        ]
    return "\n".join(lines) + "\n"


def write(result: dict[str, Any], cfg: Config) -> Path:
    path = tf_path(result["normalized"]["email"], cfg)
    if path.exists():
        raise FileExistsError(f"{path} は既に存在します")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(result), encoding="utf-8")
    return path
