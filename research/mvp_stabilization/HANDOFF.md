# CoinCloudX 관찰용 MVP 실행과 인계

2026-12-02 기준, BTCUSDT 현물 마감 일봉으로 로컬에서 사용할 수 있다. Binance 공개 시세에 API 키가 필요하지 않다. 서버와 차트에서 통합 요약을 각각 켜야 한다. 검증 대상은 마감 시점과 후보 상태·근거의 일관성이다.

## 다음 기기에서 시작

아래 PowerShell 명령의 시작 위치는 저장소 루트다. 기존 기기에서는 먼저 `git status --short --branch`를 확인한다. 미커밋 작업이 있는 체크아웃은 그대로 두고 별도 디렉터리에 복제할 수 있다.

```powershell
git fetch origin
git switch chore/mvp-stabilization
git pull --ff-only
git status --short --branch
```

새 기기에서는 `git clone --branch chore/mvp-stabilization https://github.com/MangBahMae/trading_app.git CoinCloudX` 후 `Set-Location CoinCloudX`로 이동한다. 기존 로컬 브랜치와 원격이 서로 앞서 있으면 `--ff-only`가 중단한다. `git log --left-right --oneline HEAD...origin/chore/mvp-stabilization`으로 양쪽 커밋을 확인할 수 있다.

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
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

**터미널 2에서 프런트**를 시작한다. 아래 명령은 전역 Node를 바꾸지 않고 검증한 버전으로 Vite를 실행한다. Node 24.15.0이 이미 기본이면 `npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort`도 사용할 수 있다.

```powershell
Set-Location frontend
npm.cmd exec --yes --package=node@24.15.0 -- node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
```

[로컬 차트](http://127.0.0.1:5173)에서 **1D → 통합 롱·숏 요약**을 켠다. **판정 근거와 원본 사건**을 펼치면 발생일·가격·무효 조건을 확인할 수 있다. [백엔드 상태](http://127.0.0.1:8000/health)와 `GET /api/unified-signals?date=YYYY-MM-DD`도 이용할 수 있다. 종료할 때는 두 터미널에서 각각 `Ctrl+C`를 누른다. 다음 실행부터 서버 실험을 끄려면 터미널 1에서 `$env:CCX_ENABLE_UNIFIED_SIGNALS = '0'`으로 설정하고 서버를 다시 시작한다.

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

## PR 의존관계와 병합 상태

| PR | 브랜치 | 대상 |
|---|---|---|
| #2 | `feat/rise-response-experiment` | `main` |
| #3 | `feat/breakout-retest-signals` | #2 |
| #4 | `feat/chart-structure-signals` | #3 |
| #5 | `feat/double-top-signals` | #4 |
| #6 | `feat/triple-structure-signals` | #5 |
| #7 | `feat/unified-signals` | #6 |
| 이번 안정화 | `chore/mvp-stabilization` | #7 |

확인 시점에 #2~#7은 모두 열린 Draft이고 각 대상 브랜치와 GitHub상 충돌이 없었다. 제출된 리뷰와 해당 HEAD의 PR 트리거 Actions 실행은 각각 0건이었다. 이번 브랜치는 로컬 검증을 마친 Draft이며 전체 체인은 리뷰를 기다린다. 선행 PR 병합 뒤에는 다음 PR의 대상과 검사를 다시 확인해야 한다.

통합 조회는 수동 스냅샷을 새로 쓰지 않는다. 이후 실제로 관찰·기록된 도형 버전 파일이 확보되면 `replay --history <이력파일>`로 안전 사본을 만들어 A를 재검사할 수 있다. 기존 상승 대응·돌파 실험이 설정된 환경에서 도형 편집을 저장하면 그 시점부터 기록된다. 수익성·실전 매매 효과는 검증 범위 밖이다.
