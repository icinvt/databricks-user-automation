"""Backlog API: 課題の取得、カスタム属性の抽出、コメント投稿。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import http
from .config import Config


class BacklogClient:
    def __init__(self, cfg: Config):
        self.cfg = cfg

    def _url(self, path: str) -> str:
        if not self.cfg.backlog_host:
            raise RuntimeError("BACKLOG_HOST が設定されていません（例: yourspace.backlog.jp）")
        return f"https://{self.cfg.backlog_host}/api/v2{path}"

    def _headers(self) -> dict[str, str]:
        if not self.cfg.backlog_api_key:
            raise RuntimeError("BACKLOG_API_KEY が設定されていません")
        # キーは URL ではなくヘッダで送る（アクセスログに残さないため）
        return {"Backlog-API-Key": self.cfg.backlog_api_key}

    def get_issue(self, issue_key: str) -> dict[str, Any]:
        return http.request("GET", self._url(f"/issues/{issue_key}"), headers=self._headers())

    def add_comment(self, issue_key: str, content: str) -> None:
        http.request(
            "POST",
            self._url(f"/issues/{issue_key}/comments"),
            headers=self._headers(),
            form={"content": content},
        )


def load_issue_from_file(path: str | Path) -> dict[str, Any]:
    """テスト用: API の代わりに JSON ファイルから課題を読む。"""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _value_to_strings(value: Any) -> list[str]:
    """カスタム属性の値を文字列のリストにそろえる。

    - 文字列/文章型: "foo"                 -> ["foo"]
    - 単一リスト型:  {"id": 1, "name": "x"} -> ["x"]
    - 複数リスト型:  [{"name": "x"}, ...]   -> ["x", ...]
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)):
        return [str(value)]
    if isinstance(value, dict):
        name = value.get("name")
        return [name] if name else []
    if isinstance(value, list):
        out: list[str] = []
        for v in value:
            out.extend(_value_to_strings(v))
        return out
    return [str(value)]


def extract_fields(issue: dict[str, Any], cfg: Config) -> dict[str, Any]:
    """課題からカスタム属性（名前・メール・グループ）を取り出す（まだ正規化しない）。"""
    by_name: dict[str, Any] = {}
    for cf in issue.get("customFields", []) or []:
        by_name[(cf.get("name") or "").strip()] = cf.get("value")

    def first(name: str) -> str:
        vals = _value_to_strings(by_name.get(name))
        return vals[0] if vals else ""

    groups_raw = _value_to_strings(by_name.get(cfg.field_group))
    return {
        "issue_key": issue.get("issueKey", ""),
        "summary": issue.get("summary", ""),
        "issue_type": (issue.get("issueType") or {}).get("name", ""),
        "name": first(cfg.field_name),
        "email": first(cfg.field_email),
        "groups": groups_raw,
        "available_fields": sorted(k for k in by_name if k),
    }
