"""Lambda ハンドラのテスト（GitHub・ECS には実際に送らない）。"""
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "handler", Path(__file__).parents[1] / "lambda" / "backlog_webhook" / "handler.py"
)
handler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handler)


class _FakeResp:
    def __init__(self, status, body=b""):
        self.status, self._body = status, body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeEcs:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def run_task(self, **kw):
        self.calls.append(kw)
        if self.fail:
            return {"tasks": [], "failures": [{"reason": "RESOURCE:CPU"}]}
        return {"tasks": [{"taskArn": "arn:aws:ecs:task/abc"}], "failures": []}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("WEBHOOK_TOKEN", "secret123")
    monkeypatch.setenv("GITHUB_REPO", "me/repo")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_dummy")
    monkeypatch.setenv("TARGET_ISSUE_TYPE", "Databricksユーザー申請")
    monkeypatch.delenv("RUNNER_LAUNCH", raising=False)
    handler._cached_token = None
    sent = []

    def fake_urlopen(req, timeout):
        sent.append(req)
        if req.full_url.endswith("generate-jitconfig"):
            return _FakeResp(201, json.dumps({"encoded_jit_config": "JIT123"}).encode())
        return _FakeResp(204)

    monkeypatch.setattr(handler.urllib.request, "urlopen", fake_urlopen)
    return sent


@pytest.fixture
def fargate(monkeypatch):
    monkeypatch.setenv("RUNNER_LAUNCH", "fargate")
    monkeypatch.setenv("ECS_CLUSTER", "dbx-runners")
    monkeypatch.setenv("ECS_TASK_DEFINITION", "dbx-gh-runner")
    monkeypatch.setenv("ECS_SUBNETS", "subnet-a, subnet-c")
    monkeypatch.setenv("ECS_SECURITY_GROUPS", "sg-1")
    ecs = _FakeEcs()
    monkeypatch.setattr(handler, "_ecs", lambda: ecs)
    return ecs


def _event(payload, token="secret123"):
    return {"requestContext": {}, "queryStringParameters": {"token": token},
            "body": json.dumps(payload), "isBase64Encoded": False}


PAYLOAD = {
    "type": 1,
    "project": {"projectKey": "DBX"},
    "content": {"key_id": 12, "issueType": {"name": "Databricksユーザー申請"}},
}


def test_dispatch_only(env):
    r = handler.lambda_handler(_event(PAYLOAD), None)
    assert r["statusCode"] == 200
    assert len(env) == 1 and env[0].full_url.endswith("/repos/me/repo/dispatches")
    assert json.loads(env[0].data) == {"event_type": "backlog-issue-created",
                                       "client_payload": {"issue_key": "DBX-12", "mode": "a"}}


def test_fargate_launch_then_dispatch(env, fargate):
    r = handler.lambda_handler(_event(PAYLOAD), None)
    assert r["statusCode"] == 200 and "runner_task" in r["body"]
    assert [q.full_url.rsplit("/", 1)[-1] for q in env] == ["generate-jitconfig", "dispatches"]
    jit_req = json.loads(env[0].data)
    assert jit_req["labels"] == ["dbx-fargate"] and jit_req["runner_group_id"] == 1
    call = fargate.calls[0]
    assert call["launchType"] == "FARGATE"
    assert call["networkConfiguration"]["awsvpcConfiguration"]["subnets"] == ["subnet-a", "subnet-c"]
    assert call["networkConfiguration"]["awsvpcConfiguration"]["assignPublicIp"] == "ENABLED"
    assert call["overrides"]["containerOverrides"][0]["environment"] == [{"name": "RUNNER_JIT_CONFIG", "value": "JIT123"}]


def test_fargate_failure_does_not_dispatch(env, monkeypatch, fargate):
    fargate.fail = True
    r = handler.lambda_handler(_event(PAYLOAD), None)
    assert r["statusCode"] == 502
    assert not any(q.full_url.endswith("dispatches") for q in env)


def test_manual_invoke(env, fargate):
    r = handler.lambda_handler({"issue_key": "dbx-3", "mode": "b"}, None)
    assert r["statusCode"] == 200
    assert json.loads(env[-1].data)["client_payload"] == {"issue_key": "DBX-3", "mode": "b"}


def test_manual_invoke_rejects_bad_key(env):
    assert handler.lambda_handler({"issue_key": "DBX-3; rm", "mode": "a"}, None)["statusCode"] == 400


def test_wrong_token(env):
    assert handler.lambda_handler(_event(PAYLOAD, token="x"), None)["statusCode"] == 403
    assert not env


def test_url_event_cannot_use_manual_path(env):
    # 関数URL 経由（requestContext あり）で issue_key を送っても手動扱いにならない
    ev = {"requestContext": {}, "issue_key": "DBX-1", "queryStringParameters": {}}
    assert handler.lambda_handler(ev, None)["statusCode"] == 403


def test_ignore_other_type(env):
    p = dict(PAYLOAD, content={"key_id": 1, "issueType": {"name": "バグ"}})
    assert "ignored" in handler.lambda_handler(_event(p), None)["body"]
    assert not env


def test_ignore_update_event(env):
    assert "ignored" in handler.lambda_handler(_event(dict(PAYLOAD, type=2)), None)["body"]
