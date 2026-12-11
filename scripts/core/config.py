"""設定値の読み込み。

すべて環境変数から読みます。ローカルでは .env ファイルにも書けます
（.env はリポジトリ直下に置き、Git には絶対にコミットしないこと）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv(path: Path) -> None:
    """簡易版の .env 読み込み（外部ライブラリ不要）。既に設定済みの環境変数は上書きしない。"""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _split(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass
class Config:
    backlog_host: str
    backlog_api_key: str
    field_name: str
    field_email: str
    field_group: str
    databricks_host: str
    databricks_token: str
    mock_groups: list[str]
    mock_users: list[str]
    allowed_email_domains: list[str]
    base_branch: str
    terraform_dir: Path

    @property
    def use_mock_databricks(self) -> bool:
        """MOCK_DATABRICKS_GROUPS があり、トークンが無いときはモックで動く。"""
        return bool(self.mock_groups) and not self.databricks_token


def load() -> Config:
    _load_dotenv(REPO_ROOT / ".env")
    e = os.environ.get
    return Config(
        backlog_host=e("BACKLOG_HOST", ""),  # 例: yourspace.backlog.jp
        backlog_api_key=e("BACKLOG_API_KEY", ""),
        field_name=e("BACKLOG_FIELD_NAME", "名前"),
        field_email=e("BACKLOG_FIELD_EMAIL", "メールアドレス"),
        field_group=e("BACKLOG_FIELD_GROUP", "グループ"),
        databricks_host=e("DATABRICKS_HOST", "").rstrip("/"),
        databricks_token=e("DATABRICKS_TOKEN", ""),
        mock_groups=_split(e("MOCK_DATABRICKS_GROUPS", "")),
        mock_users=_split(e("MOCK_DATABRICKS_USERS", "")),
        allowed_email_domains=[d.lower() for d in _split(e("ALLOWED_EMAIL_DOMAINS", ""))],
        base_branch=e("BASE_BRANCH", "main"),
        terraform_dir=REPO_ROOT / e("TERRAFORM_DIR", "terraform"),
    )
