# CoinCloudX 관찰용 MVP 실행과 인계

현재 사용용 시작·종료 도구, 8개 요소의 API·화면 연결, 백업·복원 절차는 [관찰용 실행 안내](../../README.md)에 있다. 아래 수동 실행 명령과 수치는 안정화 시점의 재현 기록이다.

2026-12-02 기준, BTCUSDT 현물 마감 일봉으로 로컬에서 사용할 수 있다. Binance 공개 시세에 API 키가 필요하지 않다. 서버와 차트에서 통합 요약을 각각 켜야 한다. 검증 대상은 마감 시점과 후보 상태·근거의 일관성이다.

## 다음 기기에서 시작

기준 브랜치는 `main`이다. 아래 PowerShell 명령의 시작 위치는 기존 저장소 루트다. 먼저 로컬 작업과 다른 worktree의 브랜치 사용 여부를 확인한다.

```powershell
git fetch origin
git status --short --branch
git worktree list
git rev-list --left-right --count main...origin/main
git diff --quiet HEAD main -- data/merged/manual_lines.db
$LASTEXITCODE
git diff --quiet main origin/main -- data/merged/manual_lines.db
$LASTEXITCODE
```

로컬 `main`이 있고, 작업 트리가 깨끗하고, 다른 worktree가 `main`을 사용하지 않아야 현재 폴더에서 아래 명령을 쓸 수 있다. 커밋 수의 왼쪽 값과 DB 비교 두 줄의 종료 코드가 모두 0인지 확인한다. 이미 현재 브랜치가 `main`이면 첫 줄을 건너뛴다.

```powershell
git switch main
if ($LASTEXITCODE -ne 0) { throw 'main 전환이 중단됐습니다. 기존 폴더를 보존하고 새 폴더를 사용하세요.' }
git pull --ff-only origin main
if ($LASTEXITCODE -ne 0) { throw '로컬과 원격 커밋을 확인하세요.' }
git status --short --branch
git rev-parse HEAD origin/main
```

로컬 변경·분기·DB 차이가 있거나 새 기기라면 기존 폴더를 보존하고 새 이름으로 복제한다. 아래 예시는 아직 없는 폴더를 사용한다. 복제본은 Git에 저장된 도형 DB로 시작한다. 개인 매매 DB와 기기별 도형 버전은 별도로 이전해야 한다.

```powershell
git clone --branch main https://github.com/MangBahMae/trading_app.git ../CoinCloudX-main
Set-Location ../CoinCloudX-main
```

**처음 한 번** Python 3.13과 Node.js를 준비한다. 검증 버전은 Python 3.13.7, Node 24.15.0이다. `backend\.venv`가 이미 있으면 가상환경 생성 줄은 건너뛴다. Windows Python Launcher가 없으면 설치된 Python 3.13의 `python.exe -m venv backend\.venv`를 사용한다.

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Push-Location frontend
npm.cmd ci
Pop-Location
```

**터미널 1에서 백엔드**를 시작한다. 플래그는 이 프로세스에만 적용된다.

```powershell
$env:CCX_ENABLE_UNIFIED_SIGNALS = '1'
$env:CCX_ENABLE_BREAKOUT_RETEST = '1'
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

**터미널 2에서 프런트**를 시작한다. 아래 명령은 전역 Node를 바꾸지 않고 검증한 버전으로 Vite를 실행한다. Node 24.15.0이 이미 기본이면 `npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort`도 사용할 수 있다.

```powershell
Set-Location frontend
npm.cmd exec --yes --package=node@24.15.0 -- node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
```

[로컬 차트](http://127.0.0.1:5173)에서 **1D → 통합 롱·숏 요약**을 켠다. **판정 근거와 원본 사건**을 펼치면 발생일·가격·무효 조건을 확인할 수 있다. [백엔드 상태](http://127.0.0.1:8000/health)와 `GET /api/unified-signals?date=YYYY-MM-DD`도 이용할 수 있다. 종료할 때는 두 터미널에서 각각 `Ctrl+C`를 누른다. 다음 실행에서 두 실험을 끄려면 백엔드 터미널에서 `CCX_ENABLE_UNIFIED_SIGNALS`와 `CCX_ENABLE_BREAKOUT_RETEST`를 모두 `0`으로 설정한 뒤 서버를 다시 시작한다.

## 확인한 데이터

| 경로 | 확인 범위 |
|---|---|
| A · 실제 시세와 당시 실제 도형 | 이 기기에 날짜별 버전 이력이 없어 결합 검증 자료 부족. 현재 그려진 좌표는 과거에 대입하지 않았다 |
| B · 실제 시세와 도형 이력 미확인 | 고정 일봉 2022-01-01~2026-10-28의 1,762봉 전체 재생. 새로 받은 같은 기간 OHLCV 전부 일치 |
| B · 최신 실거래소 수집 | 2022-01-01~2026-12-01의 1,796봉. 12-02 12:53 UTC 기준 마지막 마감일 지연 0일. 누락·중복·역순 0, 진행 봉 1개 제외 |
| C · 합성 시세와 도형 | 6개 사례 94봉. 실제 자료에서 볼 수 없던 트리플 양방향 넥라인 재시험을 포함 |

고정 시세에서 **신규 롱 7건·숏 35건**이 발행됐다. 롱은 14일 동안 14개 후보·일, 숏은 884일 동안 1,482개 후보·일이었다. 후보·일은 동일 후보의 유지일마다 1씩 센 값이다. 대표 판단이 충돌한 날은 343일이다. 기존 엔진이 고정 만료일을 두지 않은 관찰·후보는 원본 가격 해제 조건까지 유지될 수 있다. 실제 도형 기록이 없는 날에는 수동 도형 기반 후보 수로 검출 성능을 판단할 수 없다.

## 실제로 고친 문제

- 고점 재시도 숏 관찰이 유지되면 원본 첫 고점이 상세에서 사라졌다. 발행일의 원본 가격과 ID를 유지일에 연결했다. 관찰 해제일은 실제 돌파 기준을 표시한다. EMA50·200 거부 관찰의 해제 기준도 당일 EMA로 맞췄다. 접촉 당시 가격은 별도로 보존한다.
- 정수 OHLC 뒤에 소수 봉이 들어오면 이미 발행된 설명의 숫자 표기가 달라졌다. 가격 자료형을 고정했다. B의 1,638일에서 상세가 바뀌었고, 그중 1,616일은 기준 가격 보완, 219일은 EMA 무효 조건 바로잡기다. 같은 날짜에서 여러 수정이 겹칠 수 있다. 대표 단계·방향·사건 발행 수의 변경은 0이다. 날짜별 변경 범위는 [재생 결과](replay_result.json)에 있다.
- 오래된 시세 캐시의 증분 조회가 1,000봉에서 끝나 최신보다 38일 뒤처지는 사례와, 중간에 누락된 캐시가 정상 반환되는 사례를 재현했다. 필요한 페이지를 모두 읽고 연속성·마감일을 대조한 후 캐시를 교체한다. UTC 날짜가 바뀌면 메모리 캐시도 갱신한다. 실패한 갱신은 기존 캐시를 보존하고, 화면에는 보관 중인 차트의 마지막 날짜와 조회 오류를 표시한다.
- 일봉·주봉 차트를 여는 조회가 구버전 수동 도형 DB의 스키마 이관을 실행할 수 있었다. 차트 조회에는 읽기 전용 연결을 사용한다. 테스트·브라우저는 임시 저장소를 사용했고 실행 전후 개인 DB 해시와 도형 이력 파일 상태를 대조했다.

## 재현과 검증

전체 재생과 비교는 원본 이력이 있을 때도 안전 사본을 사용한다. 아래 두 번째 실행을 끝내면 날짜별 전체 결과를 Git 제외 디렉터리에서 확인할 수 있다.

```powershell
New-Item -ItemType Directory -Force output\mvp_stabilization | Out-Null
.\backend\.venv\Scripts\python.exe -X utf8 -B -m research.mvp_stabilization.replay --capture-base output/mvp_stabilization/baseline.json
.\backend\.venv\Scripts\python.exe -X utf8 -B -m research.mvp_stabilization.replay --compare output/mvp_stabilization/baseline.json --output output/mvp_stabilization/audited.json
.\backend\.venv\Scripts\python.exe -X utf8 -B -m research.unified_signals.check_regression --base bfbaec6
.\backend\.venv\Scripts\python.exe -X utf8 -B -m research.mvp_stabilization.live_check --source latest
```

위 도구의 전후 비교 기준은 통합 MVP 커밋 `bfbaec6`이다. 독립 가격 검사는 원본 OHLC, 넥라인, 접촉·종가, 기존 경계·표시 기한을 대조한다. 44개 실제 전환 접두와 94개 합성 접두를 확인했고, 뒤에 봉이나 뒤늦게 등록된 도형을 추가해도 과거 결과 변경은 0건이었다. 가격 기준이 없는 급락 속도·도형 미확인 관찰은 수치 기준을 만들지 않고 표시한다.

기존 일봉 실험 6종과 일봉·주봉 대시보드 및 시장 상태 API의 JSON 99건은 기준 커밋과 모두 일치했다. 실제 Edge에서는 날짜 선택 26회와 실패 후 복구를 검증했다. 1D 통합 토글은 기본 OFF, 1W에는 통합 패널을 표시하지 않는다. [날짜별 브라우저 점검과 명령](MARKET_BROWSER.md)

| 최종 검사 | 통과 및 제한 |
|---|---|
| 백엔드 / 재생 실행기 / 프런트 | pytest 563개 / 실행기 보호 테스트 9개 / Vitest 200개 통과. TypeScript와 프로덕션 빌드 통과 |
| 독립 OHLC·상태 대조 | B 9,014개 통과, 실패 0, 자료 부족 1, 규칙 적용 외 2,830. C 521개 통과, 실패 0, 규칙 적용 외 72 |
| 충돌일 추가 대조 | 343일의 롱 375개·숏 2,224개 사건-일이 당일 원본 활성 또는 신규. 유지 후보 424개 모두 가격 경계 유효. 만료일이 있는 13개 전부 기한 내, 411개는 원래 기한 없음 |
| 브라우저 | B 24회, C 2회. 시장·판단·주의, 사건 카드 120개, 원본 ID 129개, 무효 조건 109개가 API와 일치 |
| 설치·실행 | 별도 Python 3.13 가상환경에서 requirements 설치·pip check·앱 import 성공. 잠금 파일 npm ci와 실제 로컬 Vite 프록시에서 최신 대시보드·통합 API HTTP 200 확인 |

백엔드에 기존 Starlette 경고 1건, 프런트 lint에 기존 경고 3건이 있다. 처음 작성한 UTC 자정 테스트의 모의 반환 형식과 합성 브라우저 검사의 임시 도형 버전 ID를 바로잡고 재실행했다. 이 기기의 전역 Node 24.11.1은 프로덕션 빌드에서 종료 코드 1을 반환했다. 위 명령의 Node 24.15.0으로 같은 소스를 빌드해 통과했다.

백엔드는 `backend`에서 `.\.venv\Scripts\python.exe -B -m pytest tests -q`, 재생기 안전성은 루트에서 `.\backend\.venv\Scripts\python.exe -B -m pytest research/mvp_stabilization/test_replay.py -q`로 확인한다. 프런트 전체 테스트에는 임시 시세 서버가 필요하다. 첫 터미널에서 루트 기준 `.\backend\.venv\Scripts\python.exe -B -m research.rise_response.validation --case fixed --port 18741`, 두 번째 터미널의 `frontend`에서 `$env:CCX_TEST_API_PORT='18741'` 설정 후 아래를 실행한다.

```powershell
npm.cmd exec --yes --package=node@24.15.0 -- node node_modules/typescript/bin/tsc --noEmit -p .
npm.cmd exec --yes --package=node@24.15.0 -- node node_modules/vitest/vitest.mjs run
npm.cmd exec --yes --package=node@24.15.0 -- node node_modules/vite/bin/vite.js build
```

## main 통합 기록

병합 전 `main`은 `226b98972654c739469532e9e1d90e43f0ec8cad`였다. 아래 원본 HEAD를 보존해 차례로 `main`에 병합했다. 각 병합 SHA의 GitHub Actions에서 백엔드 테스트와 프런트 빌드는 성공했고 EC2 배포는 건너뛰었다.

| PR | 병합 전 대상 | 원본 HEAD | 병합 후 main과 검사 |
|---|---|---|---|
| [#9](https://github.com/MangBahMae/trading_app/pull/9) | `main` | `31d013400eedfe51b004c2691c77723dc4b0c90f` | [e72d508](https://github.com/MangBahMae/trading_app/commit/e72d508c9956c9b0908b1d826c186ef0c28ae837) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46888879852) |
| [#2](https://github.com/MangBahMae/trading_app/pull/2) | `main` | `5caf1b344701ee42b238d7ff6baa75c277cc5f92` | [950ae8f](https://github.com/MangBahMae/trading_app/commit/950ae8fce5d9454c99455d52a91f05dc6784e7ef) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46889149083) |
| [#3](https://github.com/MangBahMae/trading_app/pull/3) | `feat/rise-response-experiment` | `82a0cc3db8f747279dc2e15fde45240448206209` | [31b6cb5](https://github.com/MangBahMae/trading_app/commit/31b6cb5869f82debe0cc15df136dad9b6ec90e47) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46889457471) |
| [#4](https://github.com/MangBahMae/trading_app/pull/4) | `feat/breakout-retest-signals` | `1b8c2ef0faf3944ae90d15675e038c607a31b084` | [2dc753e](https://github.com/MangBahMae/trading_app/commit/2dc753e109c332beb58556dfea46241b2c126083) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46889701089) |
| [#5](https://github.com/MangBahMae/trading_app/pull/5) | `feat/chart-structure-signals` | `2eac631bc66e76fc6f547be2eb698d881c30d01e` | [ac0be80](https://github.com/MangBahMae/trading_app/commit/ac0be809869ab958b7e14ed22b46e83e27be5446) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46890038062) |
| [#6](https://github.com/MangBahMae/trading_app/pull/6) | `feat/double-top-signals` | `98f72436549c9ecaeb85399392319f373392ae83` | [c6080cd](https://github.com/MangBahMae/trading_app/commit/c6080cd85c7af1a9feb7822b0c2a25499a1256ef) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46890314896) |
| [#7](https://github.com/MangBahMae/trading_app/pull/7) | `feat/triple-structure-signals` | `bfbaec6b03d3c742e9c3887d6998fa18f06a73f2` | [21f275b](https://github.com/MangBahMae/trading_app/commit/21f275b9701bc758d930ec44884a64e0b52b79b0) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46890564460) |
| [#8](https://github.com/MangBahMae/trading_app/pull/8) | `feat/unified-signals` | `fe9aa6e649dfa7576e5384dea4bdadc0eb1c608d` | [066412a](https://github.com/MangBahMae/trading_app/commit/066412a6552a3457865a19abafc49571fcfab8b6) · [검사](https://github.com/MangBahMae/trading_app/actions/runs/46890842328) |

안정화 병합 직후 `066412a6552a3457865a19abafc49571fcfab8b6`과 `fe9aa6e`의 파일 차이는 #9의 배포 워크플로와 운영 안내 두 개였다. 이 인계 문서는 후속 문서 커밋으로 갱신했다.

## 도형 이력 기록

기본 이력 경로는 `data/rapid_drop_support_versions.jsonl`이다. 다른 경로를 사용할 때는 백엔드를 시작하기 전에 `CCX_RAPID_DROP_SUPPORT_HISTORY`를 해당 도형 DB와 짝이 맞는 이력 파일의 절대 경로로 설정한다. 통합 조회만 켜면 이력은 읽기 전용이다. 위 실행 예처럼 돌파·재시험 서버 플래그도 켜면, 일봉 도형을 저장·수정·삭제할 때 그 시점의 상태가 UTC로 기록된다. 도형 편집 기록에는 돌파·재시험 화면 토글이 필요하지 않다. 상승 대응 또는 급락 대응 서버 플래그도 같은 기록 기능을 켠다.

임시 DB의 실제 도형 API 15건에서 생성 전 미확인, 생성일 최초 버전, 수정일 새 버전, 삭제일 활성 종료를 확인했다. 같은 UTC 날짜의 편집도 개별 기록되며 일봉 조회는 마감 시점의 상태를 사용한다. 실제 과거 도형 이력이 없는 기간은 검증 자료 부족으로 남는다.
