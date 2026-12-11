"""Backlog Webhook を受けて GitHub Actions を起動する Lambda（Python 3.12 / 追加ライブラリ不要）。

流れ:
  Backlog「課題の追加」Webhook → この Lambda（関数URL）
    → (RUNNER_LAUNCH=fargate のとき) 1回限りのランナー登録情報を発行し、Fargate タスクを起動
    → GitHub repository_dispatch（workflow を起動）

手動テスト（Lambda コンソールのテストから直接実行）:
  {"issue_key": "DBX-1", "mode": "a"}   ← 関数URL を通らない直接実行のときだけ受け付ける

環境変数:
  WEBHOOK_TOKEN      Webhook URL に付ける合言葉（?token=...）
  GITHUB_REPO        owner/repo
  GITHUB_TOKEN       Fine-grained PAT
                       Contents: Read and write（repository_dispatch 用）
                       Administration: Read and write（Fargate ランナーの登録情報の発行用）
  GITHUB_TOKEN_SECRET_ARN  （任意）Secrets Manager のシークレット ARN。設定時はこちらを優先
  TARGET_ISSUE_TYPE  （任意）この課題種別名のときだけ起動
  DEFAULT_MODE       a または b（既定 a）

  --- Fargate ランナー（RUNNER_LAUNCH=fargate のときだけ使用）---
  RUNNER_LAUNCH        fargate / none（既定 none: ランナーを起動しない。GitHub ホストや常駐ランナー向け）
  RUNNER_LABEL         ランナーに付けるラベル（既定 dbx-fargate）。workflow の RUNNER_LABELS と合わせる
  ECS_CLUSTER          クラスタ名（例: dbx-runners）
  ECS_TASK_DEFINITION  タスク定義のファミリー名（例: dbx-gh-runner）
  ECS_CONTAINER_NAME   コンテナ名（既定 runner）
  ECS_SUBNETS          サブネットID（カンマ区切り。パブリックサブネット）
  ECS_SECURITY_GROUPS  セキュリティグループID（カンマ区切り。受信ルールなし）
"""
from __future__ import annotations

import base64
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request

ISSUE_CREATED = 1  # Backlog Webhook の type: 1 = 課題の追加
ISSUE_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*-[0-9]+$")

_cached_token: str | None = None


def _github_token() -> str:
    global _cached_token
    if _cached_token:
        return _cached_token
    arn = os.environ.get("GITHUB_TOKEN_SECRET_ARN")
    if arn:
        import boto3  # Lambda 実行環境に最初から入っている

        _cached_token = boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"]
    else:
        _cached_token = os.environ["GITHUB_TOKEN"]
    return _cached_token


def _ecs():
    import boto3

    return boto3.client("ecs")


def _resp(status: int, message: str) -> dict:
    print(json.dumps({"status": status, "message": message}, ensure_ascii=False))
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"message": message}, ensure_ascii=False)}


def _github(method: str, path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        method=method,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {_github_token()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "backlog-webhook-lambda",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read() if hasattr(r, "read") else b""
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub API {path} -> {e.code}: {e.read().decode()[:300]}") from None


def _parse_body(event: dict) -> dict:
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    if body.startswith("payload="):  # 念のため form 形式にも対応
        from urllib.parse import parse_qs

        body = parse_qs(body)["payload"][0]
    return json.loads(body)


def launch_fargate_runner(issue_key: str) -> str | None:
    """1回限りのランナー登録情報（JIT config）を発行し、Fargate タスクを起動する。起動したタスクARNを返す。"""
    if os.environ.get("RUNNER_LAUNCH", "none") != "fargate":
        return None
    repo = os.environ["GITHUB_REPO"]
    label = os.environ.get("RUNNER_LABEL", "dbx-fargate")
    name = f"dbx-{issue_key.lower()}-{int(time.time())}"

    _, jit = _github("POST", f"/repos/{repo}/actions/runners/generate-jitconfig", {
        "name": name,
        "runner_group_id": 1,  # 既定のランナーグループ
        "labels": [label],
        "work_folder": "_work",
    })
    res = _ecs().run_task(
        cluster=os.environ["ECS_CLUSTER"],
        taskDefinition=os.environ["ECS_TASK_DEFINITION"],
        launchType="FARGATE",
        count=1,
        startedBy=f"backlog-{issue_key}"[:36],
        networkConfiguration={"awsvpcConfiguration": {
            "subnets": [s.strip() for s in os.environ["ECS_SUBNETS"].split(",") if s.strip()],
            "securityGroups": [s.strip() for s in os.environ["ECS_SECURITY_GROUPS"].split(",") if s.strip()],
            "assignPublicIp": "ENABLED",  # NAT なしで外に出るため
        }},
        overrides={"containerOverrides": [{
            "name": os.environ.get("ECS_CONTAINER_NAME", "runner"),
            "environment": [{"name": "RUNNER_JIT_CONFIG", "value": jit["encoded_jit_config"]}],
        }]},
    )
    if res.get("failures") or not res.get("tasks"):
        raise RuntimeError(f"RunTask 失敗: {res.get('failures')}")
    arn = res["tasks"][0]["taskArn"]
    print(json.dumps({"runner": name, "task": arn}))
    return arn


def dispatch(issue_key: str, mode: str) -> None:
    repo = os.environ["GITHUB_REPO"]
    _github("POST", f"/repos/{repo}/dispatches", {
        "event_type": "backlog-issue-created",
        "client_payload": {"issue_key": issue_key, "mode": mode},
    })


def start(issue_key: str, mode: str) -> dict:
    if not ISSUE_KEY_RE.match(issue_key) or mode not in ("a", "b"):
        return _resp(400, f"invalid issue_key/mode: {issue_key} {mode}")
    try:
        task = launch_fargate_runner(issue_key)  # 失敗したら workflow は起動しない（待ち続けるジョブを作らない）
        dispatch(issue_key, mode)
    except Exception as e:  # noqa: BLE001
        return _resp(502, f"{issue_key}: {e}")
    return _resp(200, f"dispatched {issue_key} mode={mode}" + (f" runner_task={task}" if task else ""))


def lambda_handler(event, context):
    # 手動テスト: コンソールからの直接実行（関数URL 経由ではない = requestContext が無い）
    if "requestContext" not in event and event.get("issue_key"):
        return start(str(event["issue_key"]).strip().upper(), event.get("mode", os.environ.get("DEFAULT_MODE", "a")))

    # 1) 合言葉の確認（Backlog の Webhook には署名がないため、URL のトークンで守る）
    token = (event.get("queryStringParameters") or {}).get("token", "")
    if not token or not hmac.compare_digest(token, os.environ.get("WEBHOOK_TOKEN", "")):
        return _resp(403, "forbidden")

    # 2) 中身の確認
    try:
        payload = _parse_body(event)
    except Exception as e:  # noqa: BLE001
        return _resp(400, f"invalid body: {e}")

    if payload.get("type") != ISSUE_CREATED:
        return _resp(200, f"ignored: type={payload.get('type')}")

    project_key = (payload.get("project") or {}).get("projectKey", "")
    content = payload.get("content") or {}
    key_id = content.get("key_id")
    if not project_key or not key_id:
        return _resp(400, "projectKey or key_id missing")
    issue_key = f"{project_key}-{key_id}"

    target_type = os.environ.get("TARGET_ISSUE_TYPE", "").strip()
    issue_type = (content.get("issueType") or {}).get("name", "")
    if target_type and issue_type != target_type:
        return _resp(200, f"ignored: issueType={issue_type} ({issue_key})")

    # 3) ランナー起動（Fargate の場合）→ workflow 起動
    return start(issue_key, os.environ.get("DEFAULT_MODE", "a"))
