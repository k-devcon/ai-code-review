# ai-code-review

조직 공통 AI 코드 리뷰어. PR 이 열리면 Claude Code CLI 가 diff 를 읽고 한국어로
총평 + 인라인 코멘트를 남깁니다.

> **v1 → v2.** v1 은 Muse Code CLI(`muse-spark-1.3-contributor`)를 썼는데 해당 모델이
> 내려가 더 이상 동작하지 않습니다. v2 는 Claude Code CLI 로 바꿨고, 시크릿 이름이
> `META_API_KEY` → `ANTHROPIC_API_KEY` 로 바뀝니다. 레포 이름도 `muse-review` → `ai-code-review` 로
> 바뀌었습니다. 호출부에서 `k-devcon/muse-review/...@v1` →
> `k-devcon/ai-code-review/...@v2` 와 시크릿 이름을 바꾸세요.

레포마다 워크플로 yml(약 110줄)과 리뷰 프롬프트(39줄)를 복사해 두던 것을 여기
한 곳으로 모은 것입니다. 도입 레포에는 호출부 10여 줄만 남습니다.

## 도입

레포에 `.github/workflows/ai-code-review.yml` 을 만듭니다.

```yaml
name: Claude Code Review

on:
  # PR 최초 생성 시에만 자동 실행. 이후 추가 커밋(synchronize)에는 반응하지 않습니다.
  pull_request:
    types: [opened]
  # 이후 재리뷰는 PR 에 `/review` 코멘트를 달아 수동으로 트리거합니다.
  issue_comment:
    types: [created]

jobs:
  review:
    uses: k-devcon/ai-code-review/.github/workflows/review.yml@v2
    secrets:
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
    permissions:
      contents: read
      pull-requests: write
      issues: write
```

그리고 레포에 `ANTHROPIC_API_KEY` 시크릿(Claude Console 에서 발급한 API 키,
`sk-ant-api03-...`)이 있어야 합니다. org 레벨 시크릿이 있으면 그것도
`secrets.ANTHROPIC_API_KEY` 로 잡힙니다.

`secrets: inherit` 이 아니라 위처럼 하나만 명시적으로 넘기세요. inherit 은 호출
레포의 **모든** 시크릿을 중앙 워크플로에 넘깁니다.

```bash
gh secret set ANTHROPIC_API_KEY --repo k-devcon/<repo>
```

이게 전부입니다. 대부분의 레포는 프롬프트를 따로 두지 않아도 됩니다.

## 레포별 리뷰 관점 추가 (선택)

범용 관점(버그/보안/품질/성능/테스트)만으로 부족한 레포 — 예를 들어 인프라
설정 레포처럼 봐야 할 것이 다른 경우 — 는 `.github/ai-code-review-focus.md` 를
두면 base 프롬프트의 `__FOCUS__` 자리에 끼워 넣습니다. 공통 규약(배지 체계,
코멘트 방식)은 그대로 물려받고 관점만 덧붙는 구조입니다.

실제 예시는 `k-devcon/k-devcon-nginx` 를 참고하세요.

**focus 파일은 호출 레포의 기본 브랜치에서만 읽습니다.** 체크아웃은 PR head 인데
프롬프트를 PR 쪽에서 읽으면, PR 하나로 리뷰어 동작 자체를 바꿀 수 있게 되기
때문입니다. 그래서 focus 를 처음 추가하는 PR 에서는 아직 반영되지 않고, 머지된
다음 PR 부터 적용됩니다.

## base 프롬프트 고치기

`prompt/base.md` 를 고치면 됩니다. 그냥 마크다운 파일입니다.

주의할 점은 두 가지뿐입니다:

- `__FOCUS__` 는 **단독 줄**로 남겨두세요. focus 파일이 있으면 그 자리에 끼워
  넣고, 없으면 빈 줄로 치환됩니다. 앞 목록과 `리뷰 방식:` 사이를 띄우는 역할도
  겸하므로 지우면 두 블록이 붙어버립니다.
- `__REPO__` / `__PR_NUMBER__` / `__HEAD_SHA__` 는 렌더 단계에서 치환됩니다.
  치환 안 된 `__대문자__` 가 남아 있으면 스텝이 실패합니다.

수정 후 로컬 검증:

```bash
ruby -ryaml -e 'y=YAML.load_file(".github/workflows/review.yml"); print y["jobs"]["review"]["steps"].find{|s|s["name"]=="Render review prompt"}["run"]' > /tmp/render.sh
mkdir -p /tmp/ws/.ai-review-base/prompt && cp prompt/base.md /tmp/ws/.ai-review-base/prompt/
RUNNER_TEMP=/tmp/x GITHUB_WORKSPACE=/tmp/ws REPO=k-devcon/foo DEFAULT_BRANCH=main \
  PR_NUMBER=1 HEAD_SHA=abc FOCUS_PATH=.github/ai-code-review-focus.md bash /tmp/render.sh
cat /tmp/x/ai-review/prompt.md
```

`base.md` 는 워크플로와 **같은 릴리스 태그**에서 읽습니다(`base-ref` 입력,
기본값 `v2`). main 에 머지해도 `v2` 태그를 옮기기 전까지는 반영되지 않습니다.

브랜치에서 프롬프트 변경을 미리 시험하려면 호출부에서 넘기세요:

```yaml
    with:
      base-ref: my-prompt-branch
```

> **왜 자동으로 못 알아내나.** 실행 중인 reusable workflow 의 ref 를 컨텍스트에서
> 얻을 방법이 없습니다. 두 가지를 시도했고 둘 다 실패했습니다:
>
> - `github.workflow_ref` — reusable workflow 안에서도 `github.*` 컨텍스트는
>   **호출한 쪽**을 가리킵니다. 이 레포가 아니라 호출 레포를 체크아웃하므로
>   체크아웃 스텝은 성공하고 그 다음에 "base.md 없음" 으로 죽습니다.
> - `github.job_workflow_sha` — 이 런너의 컨텍스트에 **존재하지 않습니다**(빈 값).
>
> 그래서 태그를 명시적으로 고정합니다. `v2` 를 낼 때는 그 파일의 `base-ref`
> 기본값도 `v2` 로 바꿔야 합니다.

## 입력값

전부 선택입니다. 기본값으로 충분한 경우가 대부분입니다.

| 입력 | 기본값 | 설명 |
|---|---|---|
| `model` | `claude-sonnet-5-5` | 별칭(`sonnet`/`opus`)이나 전체 모델 ID |
| `reasoning-effort` | `medium` | `low`/`medium`/`high`/`xhigh`/`max` |
| `max-model-steps` | `30` | `claude --max-turns` |
| `focus-path` | `.github/ai-code-review-focus.md` | 레포별 관점 파일. 없으면 이전 경로 `.github/muse-review-focus.md` 도 읽음 |
| `base-ref` | `v2` | base 프롬프트를 가져올 ref. 보통 건드리지 않음 |
| `runs-on` | `self-hosted` | |
| `timeout-minutes` | `20` | 실측 리뷰 소요는 5~6분 수준 |

```yaml
    with:
      reasoning-effort: high
      timeout-minutes: 30
```

## 버전 고정

`@v2` 태그를 쓰세요. `@main` 으로 걸면 여기 머지되는 순간 전 레포 리뷰어 동작이
바뀝니다.

`v2` 는 이동하는 태그(moving tag)라 호환되는 개선은 자동으로 따라옵니다.
호환이 깨지는 변경은 `v3` 로 나가고, `v2` 는 그대로 둡니다.

```bash
# 릴리스
git tag -f v2 && git push -f origin v2
```

## 보안

이 레포에 push 할 수 있는 사람은 **모든 레포의 리뷰어 동작을 바꿀 수 있습니다.**
main 브랜치 보호를 반드시 걸어 두세요.

에이전트와 게시를 분리해 두었습니다. 리뷰 코멘트에 러너 환경변수가 섞여 게시된
사고 이후의 구조입니다.

- **에이전트(`Claude Code Review` 스텝)**: `env -i` 로 환경을 끊고 PATH/HOME/LANG 과
  `ANTHROPIC_API_KEY` 만 넘깁니다(Claude Code 는 키를 stdin 으로 받는 옵션이 없음).
  `GH_TOKEN` 은 없고, `--tools Read,Grep,Glob` 이라 셸·쓰기·웹 도구가 아예 없어
  `env`, `printenv`, `$(...)` 같은 명령을 실행할 수 없습니다. `--permission-mode dontAsk`
  라 워크스페이스 밖 파일 읽기도 거부됩니다. `--bare` 로 PR head 의 `CLAUDE.md`·hooks·
  플러그인을, `--setting-sources user` 로 PR head 의 `.claude/settings*.json` 을,
  `--strict-mcp-config` 로 `.mcp.json` 을 무시합니다(PR 이 설정의 `env` 로
  `ANTHROPIC_BASE_URL` 을 바꿔 키를 빼가는 경로 차단). HOME 은 임시 디렉터리,
  `--no-session-persistence` 로 세션 기록도 남기지 않습니다.
  diff 는 렌더 스텝이 받아 프롬프트에 붙이고, 체크아웃은 `persist-credentials: false`
  라 `.git/config` 에 토큰이 남지 않습니다. 리뷰는 `prompt/output-schema.json`
  형태의 최종 응답(`--json-schema`, 결과의 `structured_output`)으로만 나옵니다.
- **게시(`Post review` 스텝)**: `scripts/post_review.py` 만 GitHub 토큰을 갖고,
  모든 본문을 `scripts/redact.py` 에 통과시킨 뒤 게시합니다. 알려진 시크릿 값,
  흔한 토큰 패턴(`ghs_`/`ghp_`/`github_pat_`/`LLM_`/`sk-`·`sk-ant-`/JWT/PEM),
  `*KEY=`/`*TOKEN=`/`*SECRET=` 값은 `[REDACTED]` 로 가리고, env 덤프처럼 보이는
  본문은 통째로 차단합니다. 하나라도 걸리면 정제본만 게시하고 job 을 **실패**
  시킵니다(로그에는 분류 이름만, 값은 남기지 않음).

필터 셀프 체크:

```bash
python3 -m unittest discover -s scripts -v
```

리뷰 job 의 권한은 `contents: read` 이고 코멘트 작성용으로만
`pull-requests: write` / `issues: write` 를 씁니다. 코드를 push 하지 않습니다.

`/review` 코멘트 트리거는 `OWNER` / `MEMBER` / `COLLABORATOR` 로 제한됩니다.
외부 기여자가 코멘트로 러너를 돌릴 수 없습니다.
