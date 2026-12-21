"""리뷰 본문이 GitHub 에 올라가기 전에 시크릿/환경변수 덤프를 걸러내는 필터.

post_review.py 가 모든 본문(총평, 인라인 코멘트)을 이 필터에 통과시킨 뒤에만
게시합니다. 표준 라이브러리만 씁니다.

필터 규칙:
  1. 알려진 시크릿 값: 게시 스텝 env 에 있는 시크릿 값 그대로를 [REDACTED] 로 바꿈.
  2. 흔한 토큰 패턴: ghs_/ghp_/gho_/ghu_/ghr_, github_pat_, LLM_..., sk-...,
     JWT 형태(eyJ...), PEM 개인키 블록.
  3. NAME=value 형태에서 NAME 에 KEY/TOKEN/SECRET/PASSWORD 등이 들어가면 값을 가림.
  4. 환경변수 덤프처럼 보이는 본문(UPPER_CASE= 가 많음)은 통째로 버림.

findings 에는 **분류 이름만** 남기고 값은 절대 담지 않습니다(로그로 새지 않도록).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

REDACTED = "[REDACTED]"

BLOCKED_BODY = (
    "⚠️ 이 코멘트는 자동 보안 필터에 의해 차단되었습니다. "
    "본문이 환경변수 덤프로 보여 게시하지 않았습니다. 워크플로 로그를 확인해 주세요."
)

# 이 개수 이상 `UPPER_CASE=` 가 나오면 env 덤프로 본다.
ENV_DUMP_THRESHOLD = 8

# 값으로 쓰기엔 너무 짧은 시크릿은 무시(오탐 방지). 실제 토큰/키는 훨씬 깁니다.
MIN_SECRET_LEN = 8

# 게시 스텝 env 에서 값 자체를 가릴 변수 이름. REVIEW_SECRET_ENV(쉼표 구분)로 추가 가능.
DEFAULT_SECRET_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "ANTHROPIC_API_KEY", "META_API_KEY", "MODEL_API_KEY")

# \b 는 한글도 단어 문자로 봐서 "토큰ghs_..." 처럼 붙은 경우를 놓친다. ASCII 기준 경계.
_B = r"(?<![A-Za-z0-9_])"

TOKEN_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("pem-private-key", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
        re.S)),
    ("github-token", re.compile(_B + r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("github-pat", re.compile(_B + r"github_pat_[A-Za-z0-9_]{20,}")),
    ("llm-key", re.compile(_B + r"LLM_[A-Za-z0-9_]{12,}")),
    ("sk-key", re.compile(_B + r"sk-[A-Za-z0-9_\-]{16,}")),
    ("jwt", re.compile(_B + r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}(?:\.[A-Za-z0-9_\-]*)?")),
]

# NAME=value (export 포함). 값은 공백/따옴표 전까지.
# `${{ secrets.X }}` / `$VAR` 같은 참조는 값이 아니므로 건드리지 않고,
# 8자 미만 값도 넘긴다(리뷰 본문에서 코드 예시를 인용하는 경우의 오탐 방지).
SECRET_ASSIGN_RE = re.compile(
    _B + r"((?:export\s+)?[A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)[A-Za-z0-9_]*)"
    r"(\s*=\s*)([\"']?)(?!\[REDACTED\])(?!\$)([^\s\"'`]{8,})",
    re.I,
)

ENV_ASSIGN_RE = re.compile(_B + r"[A-Z][A-Z0-9_]{2,}=")


@dataclass
class Result:
    text: str
    findings: list[str] = field(default_factory=list)
    blocked: bool = False

    @property
    def triggered(self) -> bool:
        return self.blocked or bool(self.findings)


def known_secrets_from_env(env: dict[str, str] | None = None) -> list[str]:
    """env 에서 시크릿 변수의 값을 모은다. 긴 것부터(부분 치환 방지)."""
    env = os.environ if env is None else env
    names = set(DEFAULT_SECRET_ENV)
    extra = env.get("REVIEW_SECRET_ENV", "") + "," + env.get("MUSE_SECRET_ENV", "")  # MUSE_ 는 v1 호환
    names |= {n.strip() for n in extra.split(",") if n.strip()}
    values = {env[n] for n in names if len(env.get(n, "")) >= MIN_SECRET_LEN}
    return sorted(values, key=len, reverse=True)


def looks_like_env_dump(text: str) -> bool:
    return len(ENV_ASSIGN_RE.findall(text)) >= ENV_DUMP_THRESHOLD


def redact(text: str, secrets: list[str] | None = None) -> Result:
    if secrets is None:
        secrets = known_secrets_from_env()
    findings: list[str] = []

    # env 덤프는 가려서 내보내도 정보(변수 이름, 경로, 내부 구성)가 새므로 통째로 버린다.
    if looks_like_env_dump(text):
        return Result(BLOCKED_BODY, ["env-dump"], blocked=True)

    for value in secrets:
        if value in text:
            text = text.replace(value, REDACTED)
            findings.append("known-secret")

    for name, pattern in TOKEN_PATTERNS:
        text, n = pattern.subn(REDACTED, text)
        if n:
            findings.append(name)

    def _assign(m: re.Match[str]) -> str:
        return f"{m.group(1)}{m.group(2)}{m.group(3)}{REDACTED}"

    text, n = SECRET_ASSIGN_RE.subn(_assign, text)
    if n:
        findings.append("secret-assignment")

    return Result(text, sorted(set(findings)))
