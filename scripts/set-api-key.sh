#!/usr/bin/env bash
# 여러 레포에 ANTHROPIC_API_KEY 시크릿을 한 번에 등록하거나, 옛 META_API_KEY 를 지운다.
#
# 사용:
#   scripts/set-api-key.sh                       # 기본 레포(web/admin/server/nginx)에 등록
#   scripts/set-api-key.sh k-devcon-nginx ...    # 레포 지정 (org 생략 가능)
#   scripts/set-api-key.sh --all                 # k-devcon 의 모든 레포(아카이브 제외)
#   pbpaste | scripts/set-api-key.sh             # 키를 stdin 으로 (프롬프트 생략)
#   scripts/set-api-key.sh --remove-old --all    # 모든 레포에서 META_API_KEY 삭제 (키 입력 없음)
#
# 키는 터미널에 에코되지 않게 읽고, gh 에는 stdin 으로만 넘긴다.
# (인자나 환경변수로 넘기면 셸 히스토리 / ps 출력에 남는다.)
# 필요 권한: 각 레포 admin (gh auth status 로 로그인 확인).
set -euo pipefail

ORG="k-devcon"
SECRET="ANTHROPIC_API_KEY"
OLD_SECRET="META_API_KEY"
DEFAULT_REPOS=(k-devcon-web k-devcon-admin k-devcon-server k-devcon-nginx)

remove_old=false
all=false
repos=()
for arg in "$@"; do
  case "$arg" in
    --remove-old) remove_old=true ;;
    --all) all=true ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "알 수 없는 옵션: $arg" >&2; exit 2 ;;
    */*) repos+=("$arg") ;;
    *) repos+=("$ORG/$arg") ;;
  esac
done
if $all && [ ${#repos[@]} -gt 0 ]; then
  echo "--all 과 레포 지정은 함께 쓸 수 없습니다." >&2; exit 2
fi

gh auth status >/dev/null 2>&1 || { echo "gh 로그인이 필요합니다: gh auth login" >&2; exit 1; }

if $all; then
  while IFS= read -r r; do [ -n "$r" ] && repos+=("$ORG/$r"); done < <(
    gh repo list "$ORG" --limit 500 --no-archived --json name --jq '.[].name' | sort)
  [ ${#repos[@]} -gt 0 ] || { echo "$ORG 에서 레포를 찾지 못했습니다." >&2; exit 1; }
elif [ ${#repos[@]} -eq 0 ]; then
  for r in "${DEFAULT_REPOS[@]}"; do repos+=("$ORG/$r"); done
fi

echo "대상 ${#repos[@]}개: ${repos[*]#"$ORG/"}"
echo
fail=0

# ── 옛 키 삭제 모드: 새 키는 입력받지 않는다 ────────────────────────
if $remove_old; then
  deleted=0; absent=0
  for repo in "${repos[@]}"; do
    if ! names=$(gh secret list --repo "$repo" --json name --jq '.[].name' 2>/dev/null); then
      echo "❌ $repo: 시크릿 조회 실패 (admin 권한 확인)"; fail=$((fail + 1)); continue
    fi
    if ! grep -qx "$OLD_SECRET" <<< "$names"; then
      echo "➖ $repo: $OLD_SECRET 없음"; absent=$((absent + 1)); continue
    fi
    if gh secret delete "$OLD_SECRET" --repo "$repo" >/dev/null 2>&1; then
      echo "🗑  $repo: $OLD_SECRET 삭제"; deleted=$((deleted + 1))
    else
      echo "❌ $repo: $OLD_SECRET 삭제 실패"; fail=$((fail + 1))
    fi
  done
  echo
  echo "삭제 $deleted · 원래 없음 $absent · 실패 $fail"
  [ "$fail" -eq 0 ]
  exit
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

ok=0
for repo in "${repos[@]}"; do
  if printf '%s' "$key" | gh secret set "$SECRET" --repo "$repo" >/dev/null 2>&1; then
    echo "✅ $repo: $SECRET 등록"; ok=$((ok + 1))
  else
    echo "❌ $repo: 등록 실패 (레포 이름/admin 권한 확인)"; fail=$((fail + 1))
  fi
done
echo
echo "등록 $ok · 실패 $fail"
[ "$fail" -eq 0 ]
