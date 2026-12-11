"""共通スクリプトのテスト（Backlog・Databricks に接続しない）。

実行: python3 -m pytest -q   （pytest が無ければ: pip install pytest）
"""
import json
from pathlib import Path

import pytest

from scripts.core import config, normalize, render_tf, run
from scripts.core.backlog_client import extract_fields, load_issue_from_file
from scripts.core.validate import validate

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    for k in ["DATABRICKS_TOKEN", "DATABRICKS_HOST", "ALLOWED_EMAIL_DOMAINS", "BACKLOG_API_KEY"]:
        monkeypatch.setenv(k, "")
    monkeypatch.setenv("MOCK_DATABRICKS_GROUPS", "data-engineers,analysts")
    monkeypatch.setenv("MOCK_DATABRICKS_USERS", "ichiro.suzuki@example.com")
    c = config.load()
    c.terraform_dir = tmp_path / "terraform"
    c.terraform_dir.mkdir()
    return c


@pytest.mark.parametrize(
    "raw,expected",
    [
        (" Taro.Yamada＠Example.com ", "taro.yamada@example.com"),
        ("ｔａｒｏ＠ｅｘａｍｐｌｅ．ｃｏｍ", "taro@example.com"),
        ("山田 <TARO@example.com>", "taro@example.com"),
        ("mailto:taro@example.com", "taro@example.com"),
        ("taro​@example.com", "taro@example.com"),
        ("taro @ example.com", "taro@example.com"),
    ],
)
def test_normalize_email(raw, expected):
    assert normalize.normalize_email(raw)[0] == expected


@pytest.mark.parametrize("bad", ["taro", "taro@", "@example.com", "taro@example", "ta..ro@example.com"])
def test_invalid_email(bad):
    assert not normalize.is_valid_email(normalize.normalize_email(bad)[0])


def test_split_groups():
    assert normalize.split_groups(["a, b、Ａ", "c"]) == ["a", "b", "c"]


def test_ok_issue(cfg):
    fields = extract_fields(load_issue_from_file(FIX / "issue_ok.json"), cfg)
    r = validate(fields, cfg)
    assert r["ok"], r["errors"]
    assert r["normalized"] == {"name": "山田 太郎", "email": "taro.yamada@example.com", "groups": ["data-engineers"]}
    assert any("Data-Engineers" in w for w in r["warnings"])  # 大文字違いのグループは警告つきで採用


def test_group_not_found(cfg):
    r = validate(extract_fields(load_issue_from_file(FIX / "issue_bad_group.json"), cfg), cfg)
    assert not r["ok"]
    assert r["errors"][0]["code"] == "group_not_found"
    assert "data-engineers" in r["errors"][0]["message"]  # 候補が出る


def test_duplicate_in_databricks(cfg):
    r = validate(extract_fields(load_issue_from_file(FIX / "issue_duplicate.json"), cfg), cfg)
    assert [e["code"] for e in r["errors"]] == ["duplicate_in_databricks"]


def test_duplicate_in_repo(cfg):
    fields = extract_fields(load_issue_from_file(FIX / "issue_ok.json"), cfg)
    render_tf.write(validate(fields, cfg), cfg)
    r = validate(fields, cfg)  # 2回目は repo 内重複で止まる
    assert [e["code"] for e in r["errors"]] == ["duplicate_in_repo"]


def test_domain_rule(cfg):
    cfg.allowed_email_domains = ["corp.example.jp"]
    r = validate(extract_fields(load_issue_from_file(FIX / "issue_ok.json"), cfg), cfg)
    assert "email_domain_not_allowed" in [e["code"] for e in r["errors"]]


def test_render_contents(cfg):
    r = validate(extract_fields(load_issue_from_file(FIX / "issue_ok.json"), cfg), cfg)
    tf = render_tf.render(r)
    assert 'resource "databricks_user" "u_taro_yamada_example_com"' in tf
    assert 'user_name    = "taro.yamada@example.com"' in tf
    assert 'display_name = "山田 太郎"' in tf
    assert 'data "databricks_group" "u_taro_yamada_example_com__data_engineers"' in tf


def test_cli_validate_exit_codes(capsys):
    # CLI はリポジトリの実際の terraform/ を見るが、fixture のメールは未登録なので OK になる
    import os
    os.environ.update({"MOCK_DATABRICKS_GROUPS": "data-engineers,analysts", "DATABRICKS_TOKEN": ""})
    assert run.main(["validate", "DBX-1", "--issue-json", str(FIX / "issue_ok.json")]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert run.main(["validate", "DBX-2", "--issue-json", str(FIX / "issue_bad_group.json")]) == 2
