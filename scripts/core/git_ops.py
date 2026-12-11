"""Git / GitHub 操作: ブランチ作成・commit・push・PR 作成。"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .config import REPO_ROOT, Config


def branch_name(issue_key: str) -> str:
    return f"backlog/{issue_key.lower()}"


def _run(cmd: list[str], *, dry_run: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    if dry_run:
        print("[dry-run]", " ".join(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=check)


def _has_origin() -> bool:
    if not shutil.which("git"):
        return False
    r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=REPO_ROOT, capture_output=True, text=True)
    return r.returncode == 0


def remote_branch_exists(branch: str, cfg: Config) -> bool | None:
    """True=ある / False=ない / None=確認できない（origin 未設定など）。"""
    if not _has_origin():
        return None
    r = subprocess.run(
        ["git", "ls-remote", "--exit-code", "--heads", "origin", branch],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if r.returncode == 0:
        return True
    if r.returncode == 2:
        return False
    return None


def create_pr(
    issue_key: str,
    files: list[Path],
    title: str,
    body: str,
    cfg: Config,
    *,
    dry_run: bool = False,
) -> str:
    """ブランチを作って files を commit・push し、PR の URL を返す。"""
    branch = branch_name(issue_key)
    rel = [str(f.relative_to(REPO_ROOT)) for f in files]
    start = subprocess.run(["git", "branch", "--show-current"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()

    _run(["git", "switch", "-c", branch], dry_run=dry_run)
    try:
        _run(["git", "add", *rel], dry_run=dry_run)
        _run(["git", "commit", "-m", f"[{issue_key}] {title}"], dry_run=dry_run)
        _run(["git", "push", "-u", "origin", branch], dry_run=dry_run)
        body_file = REPO_ROOT / ".pr_body.tmp.md"
        if not dry_run:
            body_file.write_text(body, encoding="utf-8")
        r = _run(
            ["gh", "pr", "create", "--base", cfg.base_branch, "--head", branch,
             "--title", f"[{issue_key}] {title}", "--body-file", str(body_file)],
            dry_run=dry_run,
        )
        if not dry_run:
            body_file.unlink(missing_ok=True)
        url = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "(dry-run)"
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"コマンド失敗: {' '.join(e.cmd)}\n{e.stderr}") from None
    finally:
        # ローカルで実行したときは元のブランチに戻る
        if start and start != branch and not dry_run:
            subprocess.run(["git", "switch", start], cwd=REPO_ROOT, capture_output=True, text=True)
    return url


def open_pr_url(issue_key: str) -> str | None:
    """その課題のブランチに開いている PR があれば URL を返す。"""
    if not shutil.which("gh"):
        return None
    r = subprocess.run(
        ["gh", "pr", "list", "--head", branch_name(issue_key), "--state", "open", "--json", "url"],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if r.returncode != 0:
        return None
    items = json.loads(r.stdout or "[]")
    return items[0]["url"] if items else None
