"""에이전트가 낸 리뷰(JSON)를 시크릿 필터에 통과시킨 뒤 PR 에 게시한다.

에이전트는 GitHub 토큰을 갖지 않고, 게시는 오직 이 스크립트가 합니다.
필터가 하나라도 걸리면 정제된 본문을 게시한 뒤 exit 1 로 job 을 실패시킵니다.
로그에는 분류 이름과 개수만 남기고 본문/값은 절대 찍지 않습니다.

사용: python3 post_review.py <review.json>
env: GH_TOKEN, REPO, PR_NUMBER, HEAD_SHA, (GITHUB_API_URL)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from redact import redact, known_secrets_from_env  # noqa: E402

NO_REVIEW = "⚠️ 리뷰 결과를 생성하지 못했습니다. 워크플로 로그를 확인해 주세요."


def parse_review(raw: str) -> tuple[str, list[dict]]:
    """에이전트 최종 응답을 (총평, 인라인 목록) 으로. JSON 이 아니면 전체를 총평으로."""
    raw = raw.strip()
    data = None
    for candidate in (raw, raw[raw.find("{"): raw.rfind("}") + 1] if "{" in raw else ""):
        try:
            data = json.loads(candidate)
            break
        except (ValueError, TypeError):
            continue
    if not isinstance(data, dict):
        return raw, []
    # Claude Code `--output-format json` 결과 래퍼: 리뷰 본문은 structured_output 에 있다.
    # 래퍼인데 structured_output 이 없으면(에러/턴 초과 등) 래퍼 메타데이터를 총평으로
    # 게시하지 않도록 빈 리뷰로 취급한다.
    if data.get("type") == "result":
        data = data.get("structured_output")
        if not isinstance(data, dict):
            return "", []
    summary = data.get("summary") if isinstance(data.get("summary"), str) else ""
    comments = []
    for c in data.get("comments") or []:
        if not isinstance(c, dict):
            continue
        path, line, body = c.get("path"), c.get("line"), c.get("body")
        if isinstance(path, str) and isinstance(line, int) and isinstance(body, str) and body.strip():
            comments.append({"path": path, "line": line, "body": body})
    return summary, comments


def api(method: str, url: str, payload: dict) -> int:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method=method,
        headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


def main() -> int:
    raw = open(sys.argv[1], encoding="utf-8", errors="replace").read() if len(sys.argv) > 1 else ""
    summary, comments = parse_review(raw)

    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    repo, pr, sha = os.environ["REPO"], os.environ["PR_NUMBER"], os.environ["HEAD_SHA"]
    secrets = known_secrets_from_env()

    findings: list[str] = []

    def clean(text: str) -> str:
        r = redact(text, secrets)
        findings.extend(r.findings)
        return r.text

    if not summary.strip():
        summary = NO_REVIEW
        findings_missing = True
    else:
        findings_missing = False
    summary = clean(summary)

    failed_inline: list[str] = []
    for c in comments:
        body = clean(c["body"])
        path = clean(c["path"])
        if path != c["path"]:
            # 경로에 시크릿이 들어간 경우는 정상 리뷰가 아니므로 인라인으로 달지 않는다.
            failed_inline.append(f"- (경로 차단됨) {body}")
            continue
        status = api("POST", f"{api_url}/repos/{repo}/pulls/{pr}/comments", {
            "body": body, "commit_id": sha, "path": path, "line": c["line"], "side": "RIGHT",
        })
        if status >= 300:
            print(f"::warning::인라인 코멘트 게시 실패(HTTP {status}): {path}:{c['line']} → 총평에 합칩니다.")
            failed_inline.append(f"- `{path}:{c['line']}` {body}")

    if failed_inline:
        summary += "\n\n---\n인라인으로 달지 못한 코멘트:\n" + "\n".join(failed_inline)

    status = api("POST", f"{api_url}/repos/{repo}/issues/{pr}/comments", {"body": summary})
    if status >= 300:
        print(f"::error::총평 코멘트 게시 실패(HTTP {status}).")
        return 1
    print(f"게시 완료: 총평 1개, 인라인 {len(comments) - len(failed_inline)}개.")

    if findings:
        counts = {k: findings.count(k) for k in sorted(set(findings))}
        detail = ", ".join(f"{k}×{v}" for k, v in counts.items())
        print(f"::error::시크릿 필터가 리뷰 본문을 정제했습니다 ({detail}). "
              "정제본만 게시됐습니다. 에이전트 출력에 시크릿/환경변수가 섞였을 수 있으니 확인하세요.")
        return 1
    if findings_missing:
        print("::error::에이전트가 리뷰 결과를 내지 않았습니다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
