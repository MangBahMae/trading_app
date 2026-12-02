# 배포 (GitHub Actions -> EC2)

main에 push하면 `.github/workflows/deploy.yml`이 실행된다.

1. **backend-test**: `backend/` pytest (고정 데이터, 네트워크 없음)
2. **frontend-build**: `npm ci && npm run build` (tsc 타입 검사 + vite 빌드). vitest는 CI에서 돌리지 않는다.
3. **deploy**는 Actions에서 수동 실행하고 1, 2가 모두 통과했을 때 진행한다.
   - 백엔드: SSH에서 개인 DB·도형 이력을 백업하고 별도 임시 폴더로 복원 검사 → 승인한 SHA로 fast-forward → 필요 시 pip 설치 → 서비스 재시작과 `/health` 확인
   - 프런트: 빌드한 `dist/`를 `FRONTEND_DIR`에 `rsync --delete-after`로 덮어쓰기 (백엔드가 성공했을 때만)

기존 대상은 Ubuntu EC2의 systemd 백엔드와 nginx 정적 프런트다. 실제 주소, 인증 경계와 서비스 설정은 배포 전 현장에서 확인한다.

---

## 최초 1회 설정 (사람이 직접)

### 0. 서버 값 확인 (서버에서)

```bash
systemctl list-units --type=service | grep -iE 'uvicorn|trading|fastapi'   # 서비스 이름
systemctl cat <서비스이름>                     # WorkingDirectory, ExecStart(venv 경로) 확인
sudo nginx -T 2>/dev/null | grep -nE 'server_name|root |alias |proxy_pass'   # 프런트 경로(root)
cd <저장소 경로> && git remote -v && git status --short && git log --oneline -1
<venv경로>/bin/python --version                 # → GitHub 변수 PYTHON_VERSION
```

여기서 확인한 값으로 아래 GitHub Variables를 채운다.

### 1. 로컬 PC: 배포 전용 SSH 키 만들기

```bash
ssh-keygen -t ed25519 -C "github-actions-deploy" -f ~/.ssh/trading_deploy -N ""
cat ~/.ssh/trading_deploy.pub     # → 서버 authorized_keys에 추가
# 전용 개인키는 관리자의 보안 채널로 GitHub Secret EC2_SSH_KEY에 등록한다.
ssh-keyscan -t ed25519,ecdsa,rsa <EC2 주소>   # → GitHub Secret EC2_KNOWN_HOSTS (출력 전체)
```

> `ssh-keyscan` 결과가 진짜 서버의 키인지 확인하려면 서버에서
> `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`의 지문과 비교한다.

### 2. 서버 (ubuntu로 접속해서)

```bash
# (1) 배포 키 등록
echo '<trading_deploy.pub 내용>' >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys

# (2) 비밀번호 로그인 꺼져 있는지 확인 - "passwordauthentication no" 여야 한다
sudo sshd -T | grep -iE 'passwordauthentication|permitrootlogin|pubkeyauthentication'
#   yes로 나오면 /etc/ssh/sshd_config.d/ 에 'PasswordAuthentication no' 추가 후
#   sudo systemctl reload ssh     (기존 SSH 세션은 닫지 말고 새 창에서 접속 확인)

# (3) 서비스 재시작만 비밀번호 없이 허용 (<서비스이름>을 실제 이름으로)
echo 'ubuntu ALL=(root) NOPASSWD: /usr/bin/systemctl restart <서비스이름>' | sudo tee /etc/sudoers.d/trading-deploy
sudo chmod 440 /etc/sudoers.d/trading-deploy
sudo visudo -cf /etc/sudoers.d/trading-deploy      # "parsed OK" 확인
sudo -n systemctl restart <서비스이름> && echo OK  # 비밀번호 없이 되는지 확인

# (4) 저장소 상태 정리: 원격은 HTTPS(public이라 인증 불필요), 작업 트리는 manual_lines.db 외에 변경 없어야 함
cd <저장소 경로>
git remote set-url origin https://github.com/MangBahMae/trading_app.git
git status --short
git fetch origin main
git diff --name-status HEAD origin/main -- data/merged/manual_lines.db data/trades.db data/rapid_drop_support_versions.jsonl

# (5) 프런트 경로에 ubuntu가 쓸 수 있어야 한다 (nginx root가 /var/www/... 처럼 root 소유인 경우)
ls -ld <FRONTEND_DIR>
sudo chown -R ubuntu:ubuntu <FRONTEND_DIR>   # 필요할 때만. nginx(www-data)는 읽기만 하면 된다

```

### 3. AWS 콘솔

- SSH 접근 범위는 운영자가 승인한 배포 경로로 제한하고 키 인증을 확인한다. 외부 서비스는 기존 HTTPS 프록시와 접근 정책을 사용한다.

### 4. GitHub (저장소 Settings)

**Settings → Environments → New environment → `production`**
- (선택) Deployment branches: `main`만 허용

**Settings → Secrets and variables → Actions → Secrets**

| 이름 | 값 |
|---|---|
| `EC2_HOST` | EC2 퍼블릭 IP 또는 DNS (Elastic IP 권장 - 재시작 시 IP가 바뀌지 않게) |
| `EC2_SSH_KEY` | `~/.ssh/trading_deploy` 개인키 전체 |
| `EC2_KNOWN_HOSTS` | `ssh-keyscan` 출력 전체 |

**Settings → Secrets and variables → Actions → Variables**

| 이름 | 예시 | 비고 |
|---|---|---|
| `APP_DIR` | `/home/ubuntu/trading_app` | 서버 저장소 경로 |
| `VENV_DIR` | `/home/ubuntu/trading_app/backend/.venv` | systemd ExecStart의 venv |
| `SERVICE_NAME` | `trading-app.service` | systemd 서비스 이름 (sudoers 줄과 글자 그대로 같아야 함) |
| `FRONTEND_DIR` | `/var/www/trading-app` | nginx `root` 경로 (index.html이 있는 곳) |
| `PYTHON_VERSION` | `3.12` | 선택. 서버 venv 버전과 맞춤 (기본 3.12) |
| `HEALTH_URL` | `http://127.0.0.1:8000/health` | 선택. uvicorn 포트가 다르면 |

### 5. 운영자 확인과 수동 배포

1. 승인한 전체 `main` SHA, 대상 URL, 유지보수 시간, 되돌릴 서버 HEAD와 프런트 배포본을 기록한다. 데이터 쓰기를 중단하고 서비스가 실제 사용하는 DB·이력 경로를 확인한다. 기본은 `APP_DIR/data`다. 별도 경로이면 Actions Variables의 `CCX_PERSONAL_DATA_DIR`, `CCX_RAPID_DROP_SUPPORT_HISTORY`를 서비스와 일치시킨다. 새 경로로 바꾸면 먼저 [개인 데이터 복원 절차](../README.md#개인-데이터-백업과-복원)를 따른다.
2. 백엔드는 루프백에 바인딩하고 기존 nginx 인증 또는 VPN 등 운영 접근제어 뒤에서 서비스한다. 프런트와 `/api/` 전체에 같은 보호를 적용한다. 앱 자체에는 사용자 인증이 없고 CORS는 인증을 제공하지 않는다. 익명 요청이 개인 정보가 담긴 대시보드·매매 API에 도달하지 않는지, 도형 편집 경로에도 동일 정책이 적용되는지 기존 프록시 설정과 무변경 요청으로 확인한다. 공개 8000/5173 포트로 개발 서버를 제공하지 않는다.
3. systemd의 서비스 환경 파일 또는 drop-in에 `CCX_ENABLE_UNIFIED_SIGNALS=1`, `CCX_ENABLE_BREAKOUT_RETEST=1`을 지정하고 변경 시 daemon-reload를 수행한다. 터미널의 환경변수는 systemd 서비스에 자동 반영되지 않는다.
4. Actions → CI/CD → **Run workflow**에서 `main`과 승인한 **40자리 release_sha**를 입력한다. 빌드 SHA·원격 main이 승인값과 일치해야 배포할 수 있다. 서버상 개인 파일을 바꿀 Git 차이, 코드 분기, 백업·복원 검사 실패가 있으면 코드 반영을 중단한다. PR과 main push는 검사만 실행한다.
5. 승인된 URL의 `/?view=observation`에서 최신 마감일·후보·근거와 인증된 API 응답을 대조한다. 재시작 후 플래그·도형·이력과 서비스 HEAD를 재확인하고 쓰기를 재개한다. 인증 실패·데이터 경로·보관 공간을 확인하지 못하면 배포를 보류한다.

---

## 운영

### 배포가 fast-forward 실패로 멈췄을 때

대부분 **서버에서 수정된 `manual_lines.db`** 와 **새 커밋의 `manual_lines.db`** 가 부딪힌 경우다. 배포 스크립트는 아무것도 덮어쓰지 않고 멈춘다.

```bash
cd <APP_DIR>
git status --short
ls -lt ~/backups/manual_lines | head    # 방금 백업이 있음
```
기존 서버 데이터와 백업을 보존한다. 새 체크아웃과 별도의 복원 폴더를 준비한 뒤 서비스 경로를 전환한다. 개인 자료는 GitHub에 올리지 않는다.

### 롤백

- 배포 전 이전 SHA의 코드·venv와 이전 프런트 정적 파일을 별도의 비공개 위치에 보관한다. nginx가 서빙하는 디렉터리에는 개인 데이터나 백업을 두지 않는다. 새 버전 점검이 실패하면 nginx/서비스를 이전 코드·venv·정적 파일 경로로 되돌려 재시작하고 헬스를 확인한다. 이후 Git의 되돌림도 일반 PR과 수동 배포를 거친다.
- 백업에는 `~/backups/manual_lines/release-*/before.sha`와 검증한 `data/` 사본이 남는다. 데이터 복구가 필요할 때만 새 개인 폴더에 복원하고 서비스의 데이터 경로를 지정한다. 구버전 앱이 별도 데이터 경로를 지원하지 않으면 새 격리 체크아웃에서 복구한다. 기존 원본과 배포 이후 편집 이력은 유지한다.

### 수동 실행 (서버에서)

```bash
cd <APP_DIR>
APP_DIR="$PWD" VENV_DIR='/설정된/venv' SERVICE_NAME='trading-app.service' DEPLOY_SHA='승인한_40자리_SHA' \
  bash deploy/deploy_backend.sh
```
