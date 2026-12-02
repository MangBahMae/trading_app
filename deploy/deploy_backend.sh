#!/usr/bin/env bash
# 서버(EC2)에서 실행되는 백엔드 배포 스크립트.
#
# GitHub Actions가 이 파일을 서버에 두지 않고 SSH 표준입력으로 흘려 실행한다
#   ssh prod "APP_DIR=... VENV_DIR=... SERVICE_NAME=... DEPLOY_SHA=... bash -s" < deploy/deploy_backend.sh
# 그래서 항상 "배포하려는 커밋의" 스크립트가 돌고, git이 실행 중인 스크립트 파일을 바꾸는 문제도 없다.
# 서버에서 손으로 돌릴 때도 같은 환경변수를 주면 된다.
#
# 순서: 개인 데이터 백업·복원 검사 -> 정확히 DEPLOY_SHA로 fast-forward -> (requirements.txt가 바뀌었으면) pip install
#       -> systemctl restart -> /health 확인
#
# 주의: data/merged/manual_lines.db는 사용자 데이터다. 절대 reset --hard / checkout 으로 덮어쓰지 않는다.
#       fast-forward가 안 되면(서버에서 바뀐 DB와 새 커밋이 충돌 등) 배포를 실패로 끝내고 사람이 처리한다.
set -euo pipefail

main() {
  : "${APP_DIR:?APP_DIR(서버의 저장소 경로)가 필요합니다}"
  : "${VENV_DIR:?VENV_DIR(백엔드 venv 경로)가 필요합니다}"
  : "${SERVICE_NAME:?SERVICE_NAME(systemd 서비스 이름)이 필요합니다}"
  : "${DEPLOY_SHA:?DEPLOY_SHA(배포할 커밋)가 필요합니다}"
  local health_url="${HEALTH_URL:-http://127.0.0.1:8000/health}"
  local backup_dir="${BACKUP_DIR:-$HOME/backups/manual_lines}"
  local py="$VENV_DIR/bin/python"

  cd "$APP_DIR"
  backup_dir="$(realpath -m "$backup_dir")"
  case "$backup_dir/" in
    "$(pwd -P)/"*) echo "백업 경로는 실제 체크아웃 밖에 있어야 합니다." >&2; exit 1 ;;
  esac
  if [[ -n "${FRONTEND_DIR:-}" ]]; then
    local public_dir private_dir history_file
    public_dir="$(realpath -e "$FRONTEND_DIR")"
    private_dir="$(realpath -m "${CCX_PERSONAL_DATA_DIR:-$APP_DIR/data}")"
    history_file="$(realpath -m "${CCX_RAPID_DROP_SUPPORT_HISTORY:-$private_dir/rapid_drop_support_versions.jsonl}")"
    if [[ "$public_dir" == / || ! -f "$public_dir/index.html" ]]; then
      echo "정적 파일 배포 디렉터리를 확인하세요." >&2; exit 1
    fi
    if [[ "$(pwd -P)/" == "$public_dir/"* || "$backup_dir/" == "$public_dir/"* ||
          "$private_dir/" == "$public_dir/"* || "$public_dir/" == "$private_dir/"* ||
          "$history_file" == "$public_dir/"* || "$public_dir/" == "$backup_dir/"* ]]; then
      echo "정적 파일 경로가 코드·개인 데이터·백업 경로와 겹칩니다." >&2; exit 1
    fi
    if [[ "$public_dir/" == "$(pwd -P)/"* && "$public_dir" != "$(pwd -P)/frontend/dist" ]]; then
      echo "체크아웃 안에서는 빌드 산출물인 frontend/dist만 정적 배포할 수 있습니다." >&2; exit 1
    fi
  fi
  echo "==> 배포 대상: $DEPLOY_SHA (현재 HEAD: $(git rev-parse HEAD))"
  git fetch --quiet origin main
  if [[ "$(git branch --show-current)" != main || "$(git rev-parse origin/main)" != "$DEPLOY_SHA" ]] ||
     ! git merge-base --is-ancestor HEAD "$DEPLOY_SHA"; then
    echo "서버 main에서 승인한 최신 SHA로 fast-forward할 수 없어 중단합니다." >&2
    exit 1
  fi
  if ! git diff --quiet HEAD "$DEPLOY_SHA" -- data/merged/manual_lines.db data/trades.db data/rapid_drop_support_versions.jsonl; then
    echo "배포 대상에 개인 파일 변경이 있습니다. 별도 코드 경로와 데이터 이전 계획이 필요합니다." >&2
    exit 1
  fi
  if ! git diff --quiet HEAD -- backend frontend deploy scripts tools; then
    echo "서버의 코드 변경을 보존하기 위해 중단합니다." >&2
    exit 1
  fi

  # 1) 코드 전환 전에 대상 커밋의 도구로 개인 파일을 백업하고 별도 폴더로 복원한다.
  # 운영자는 이 단계 전에 도형·거래 쓰기를 중지하고 systemd와 같은 데이터 경로를 지정한다.
  (
    umask 077
    mkdir -p "$backup_dir"
    backup=$(mktemp -d "$backup_dir/release-XXXXXXXX")
    bundle=$(mktemp -d)
    trap 'rm -rf -- "$bundle"' EXIT
    mkdir "$bundle/program"
    git archive "$DEPLOY_SHA" tools/personal_backup.py backend/app/services/personal_data_paths.py \
      backend/app/services/rapid_drop_support_history.py | tar -x -C "$bundle/program"
    export CCX_PERSONAL_DATA_DIR="${CCX_PERSONAL_DATA_DIR:-$APP_DIR/data}"
    "$py" "$bundle/program/tools/personal_backup.py" backup "$backup/data"
    "$py" "$bundle/program/tools/personal_backup.py" restore "$backup/data" "$bundle/restored"
    git rev-parse HEAD > "$backup/before.sha"
    echo "==> 개인 데이터 백업 및 복원 검사 완료: $backup"
  )

  # 2) 코드 갱신: 정확히 테스트를 통과한 커밋으로만 fast-forward
  local req="backend/requirements.txt"
  local old_req_hash
  old_req_hash="$(sha256sum "$req" | cut -d' ' -f1)"

  if ! git merge --ff-only "$DEPLOY_SHA"; then
    echo "!!! fast-forward 실패 - 배포 중단 (서버 파일은 그대로 둠)" >&2
    echo "!!! 서버의 로컬 변경 사항:" >&2
    git status --short >&2
    echo "!!! manual_lines.db 충돌이면 deploy/README.md의 '배포가 fast-forward 실패로 멈췄을 때'를 보세요." >&2
    exit 1
  fi

  # 3) 의존성: requirements.txt가 바뀌었을 때만 설치
  local new_req_hash
  new_req_hash="$(sha256sum "$req" | cut -d' ' -f1)"
  if [[ "$old_req_hash" != "$new_req_hash" || "${FORCE_PIP:-0}" == "1" ]]; then
    echo "==> requirements.txt 변경됨 - pip install"
    "$py" -m pip install --quiet -r "$req"
  else
    echo "==> requirements.txt 변경 없음 - pip 건너뜀"
  fi

  # 4) 재시작 (-n: sudoers 설정이 없으면 비밀번호를 기다리지 않고 바로 실패)
  echo "==> sudo systemctl restart $SERVICE_NAME"
  sudo -n systemctl restart "$SERVICE_NAME"

  # 5) 헬스체크 (최대 약 30초)
  for i in $(seq 1 15); do
    if curl -fsS --max-time 3 "$health_url" >/dev/null; then
      echo "==> 헬스체크 통과 ($health_url, ${i}회차)"
      echo "==> 배포 완료: $(git rev-parse --short HEAD)"
      return 0
    fi
    sleep 2
  done

  echo "!!! 헬스체크 실패: $health_url" >&2
  echo "서버에서 서비스 로그를 확인하세요. 개인 데이터가 있을 수 있어 Actions 로그에는 복사하지 않습니다." >&2
  exit 1
}

main "$@"
