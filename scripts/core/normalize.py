"""表記揺れの正規化（決定的な処理。同じ入力なら必ず同じ結果）。"""
from __future__ import annotations

import re
import unicodedata

# 見た目では分からない文字（ゼロ幅スペース、BOM など）
_INVISIBLE = re.compile(r"[​-‏ - ⁠-⁯﻿]")
_WHITESPACE = re.compile(r"\s+")
# 実用上十分なメールアドレスの形式チェック（RFC の完全再現はしない）
_EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}$")
_ANGLE = re.compile(r"<([^<>]+)>")


def nfkc(text: str) -> str:
    """全角英数字・全角記号・全角スペースを半角に、見えない文字を削除。"""
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text or ""))


def normalize_email(raw: str) -> tuple[str, list[str]]:
    """メールアドレスを正規化し、(正規化後, 変更点の説明リスト) を返す。

    例: "　Taro.Yamada＠Example.COM " -> "taro.yamada@example.com"
    """
    notes: list[str] = []
    s = nfkc(raw)
    if s != (raw or ""):
        notes.append("全角文字・見えない文字を半角に変換/削除")
    m = _ANGLE.search(s)  # "山田 <taro@example.com>" 形式
    if m:
        s = m.group(1)
        notes.append("<> の中のアドレスだけを抽出")
    if s.lower().startswith("mailto:"):
        s = s[7:]
        notes.append("mailto: を削除")
    no_space = _WHITESPACE.sub("", s)
    if no_space != s:
        notes.append("空白を削除")
    s = no_space.strip(".,;:、。")
    lowered = s.lower()
    if lowered != s:
        notes.append("小文字に統一")
    return lowered, notes


def is_valid_email(email: str) -> bool:
    return bool(_EMAIL_RE.match(email)) and ".." not in email


def normalize_name(raw: str) -> str:
    """表示名: 全角→半角、連続空白を1つに、前後の空白を削除。"""
    return _WHITESPACE.sub(" ", nfkc(raw)).strip()


def split_groups(values: list[str]) -> list[str]:
    """グループ: カンマ・読点・改行区切りにも対応し、重複を除く（順序は維持）。"""
    out: list[str] = []
    for v in values:
        for part in re.split(r"[,、，\n;；]", nfkc(v)):
            p = _WHITESPACE.sub(" ", part).strip()
            if p and p.lower() not in [o.lower() for o in out]:
                out.append(p)
    return out


def slug(text: str) -> str:
    """Terraform のリソース名・ファイル名に使える文字だけにする。"""
    s = re.sub(r"[^a-z0-9]+", "_", nfkc(text).lower()).strip("_")
    return s or "x"
