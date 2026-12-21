#!/usr/bin/env bash
# 여러 레포에 ANTHROPIC_API_KEY 시크릿을 한 번에 등록하거나, 옛 META_API_KEY 를 지운다.
#
# 사용:
#   scripts/set-api-key.sh                       # 기본 레포(web/admin/server/nginx)에 등록
#   scripts/set-api-key.sh k-devcon-nginx ...    # 레포 지정 (org 생략 가능)
#   pbpaste | scripts/set-api-key.sh             # 키를 stdin 으로 (프롬프트 생략)
#   scripts/set-api-key.sh --remove-old          # META_API_KEY 삭제만 (키 입력 없음)
#   scripts/set-api-key.sh --remove-old --force devcore ...
#                                                # ANTHROPIC_API_KEY 없는 레포도 삭제
#
# --remove-old 는 기본적으로 ANTHROPIC_API_KEY 가 이미 있는 레포에서만 지운다.
# (새 키 없이 옛 키만 지워 리뷰가 아예 못 돌게 되는 것을 막기 위함)
# 키는 터미널에 에코되지 않게 읽고, gh 에는 stdin 으로만 넘긴다.
# (인자나 환경변수로 넘기면 셸 히스토리 / ps 출력에 남는다.)
# 필요 권한: 각 레포 admin (gh auth status 로 로그인 확인).
set -euo pipefail

ORG="k-devcon"
SECRET="ANTHROPIC_API_KEY"
OLD_SECRET="META_API_KEY"
DEFAULT_REPOS=(k-devcon-web k-devcon-admin k-devcon-server k-devcon-nginx)

remove_old=false
force=false
repos=()
for arg in "$@"; do
  case "$arg" in
    --remove-old) remove_old=true ;;
    --force) force=true ;;
    -h|--help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "알 수 없는 옵션: $arg" >&2; exit 2 ;;
    */*) repos+=("$arg") ;;
    *) repos+=("$ORG/$arg") ;;
  esac
done
if [ ${#repos[@]} -eq 0 ]; then
  for r in "${DEFAULT_REPOS[@]}"; do repos+=("$ORG/$r"); done
fi
if $force && ! $remove_old; then
  echo "--force 는 --remove-old 와 함께만 씁니다." >&2; exit 2
fi

gh auth status >/dev/null 2>&1 || { echo "gh 로그인이 필요합니다: gh auth login" >&2; exit 1; }

secret_names() {
  gh secret list --repo "$1" --json name --jq '.[].name'
}

show_status() {
  echo
  echo "확인:"
  for repo in "${repos[@]}"; do
    printf '  %s: ' "$repo"
    gh secret list --repo "$repo" --json name,updatedAt \
      --jq "[.[] | select(.name==\"$SECRET\" or .name==\"$OLD_SECRET\") | \"\(.name) (\(.updatedAt))\"] | join(\", \")" 2>/dev/null || echo "조회 실패"
  done
}

echo "대상: ${repos[*]}" >&2
fail=0

# ── 옛 키 삭제 모드: 새 키는 입력받지 않는다 ────────────────────────
if $remove_old; then
  for repo in "${repos[@]}"; do
    if ! names=$(secret_names "$repo" 2>/dev/null); then
      echo "❌ $repo: 시크릿 조회 실패 (레포 이름/admin 권한 확인)"; fail=1; continue
    fi
    if ! grep -qx "$OLD_SECRET" <<< "$names"; then
      echo "➖ $repo: $OLD_SECRET 없음"; continue
    fi
    if ! $force && ! grep -qx "$SECRET" <<< "$names"; then
      echo "⏭  $repo: $SECRET 이 아직 없어 건너뜀 (강제로 지우려면 --force)"; continue
    fi
    if gh secret delete "$OLD_SECRET" --repo "$repo" >/dev/null 2>&1; then
      echo "🗑  $repo: $OLD_SECRET 삭제"
    else
      echo "❌ $repo: $OLD_SECRET 삭제 실패"; fail=1
    fi
  done
  show_status
  exit $fail
fi

# ── 등록 모드 ───────────────────────────────────────────────────────
if [ -t 0 ]; then
  printf '%s 값을 붙여넣으세요(화면에 표시되지 않음): ' "$SECRET" >&2
  IFS= read -rs key; echo >&2
else
  IFS= read -r key || true
fi
key="${key//[$'\r\n ']/}"
unset_key() { key=""; }
trap unset_key EXIT

[ -n "$key" ] || { echo "키가 비어 있습니다." >&2; exit 1; }
case "$key" in
  sk-ant-*) ;;
  *) echo "경고: 키가 sk-ant- 로 시작하지 않습니다. 그래도 계속합니다." >&2 ;;
esac

for repo in "${repos[@]}"; do
  if printf '%s' "$key" | gh secret set "$SECRET" --repo "$repo" >/dev/null 2>&1; then
    echo "✅ $repo: $SECRET 등록"
  else
    echo "❌ $repo: 등록 실패 (레포 이름/admin 권한 확인)"
    fail=1
  fi
done

show_status
exit $fail
