"""Databricks（ワークスペースの SCIM API）: ユーザーとグループの存在確認。

書き込みは一切しません（ユーザー作成は Terraform の役目）。
MOCK_DATABRICKS_GROUPS が設定され DATABRICKS_TOKEN が空のときはモックで動きます。
"""
from __future__ import annotations

from . import http
from .config import Config

_SCIM = "/api/2.0/preview/scim/v2"


class DatabricksClient:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.mock = cfg.use_mock_databricks

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.cfg.databricks_token}"}

    def _check(self) -> None:
        if not self.cfg.databricks_host or not self.cfg.databricks_token:
            raise RuntimeError(
                "DATABRICKS_HOST / DATABRICKS_TOKEN が設定されていません"
                "（接続せずに試す場合は MOCK_DATABRICKS_GROUPS を設定）"
            )

    def list_group_names(self) -> list[str]:
        if self.mock:
            return list(self.cfg.mock_groups)
        self._check()
        names: list[str] = []
        start, count = 1, 100
        while True:
            res = http.request(
                "GET",
                f"{self.cfg.databricks_host}{_SCIM}/Groups",
                headers=self._headers(),
                params={"attributes": "displayName", "startIndex": start, "count": count},
            )
            resources = res.get("Resources", []) or []
            names.extend(r.get("displayName", "") for r in resources if r.get("displayName"))
            total = int(res.get("totalResults", len(names)))
            start += len(resources)
            if not resources or start > total:
                break
        return names

    def user_exists(self, email: str) -> bool:
        if self.mock:
            return email.lower() in [u.lower() for u in self.cfg.mock_users]
        self._check()
        res = http.request(
            "GET",
            f"{self.cfg.databricks_host}{_SCIM}/Users",
            headers=self._headers(),
            params={"filter": f'userName eq "{email}"', "attributes": "userName"},
        )
        return any(
            (r.get("userName") or "").lower() == email.lower() for r in res.get("Resources", []) or []
        )
