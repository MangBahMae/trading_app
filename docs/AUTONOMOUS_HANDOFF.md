## 2026-12-05 후속: 수집 manifest 원본 재생 검증 및 실행 연결

- 시작 main 00d7437, #18 23e03f9, #19 c0cd5c3, #20 dfd86db, 열린 #17~20 및 AGENTS.md 확인. #18 직전 CI run 47434834107은 성공 상태(이번 변경 아님).
- 신규 `backend/app/services/forward_verify.py`: manifest/기존 이력/병합 CSV SHA-256 확인, 원본 ZIP/CHECKSUM을 임시 폴더에서 collect로 재생하고 전체 메타데이터(재현 불가 관찰시각은 UTC 형식만 확인) 및 병합 바이트를 대조한다. 해시를 다시 작성한 CSV도 원본과 다르면 거부. 출처·미사용 여부·기록시각을 인증하지 않는다. manifest 1 MiB 및 기존 CSV 8 MiB 상한은 구현상 방어 제한. 원본 및 사용자 DB에는 쓰지 않는다. 평가 CLI는 #19 동결 평가기와 함께 있는 격리 사본에서만 실행 가능하며 기존 고정 이력의 SHA와 기간/주요 상수 일치를 확인하고 기존 겹침 날짜 이후만 평가한다. 새 JSON 경로만 허용한다.
- 실행 예(저장소 루트, 검증 전용): `PYTHONPATH=backend python -m app.services.forward_verify --history backend/tests/fixtures/BTCUSDT_1d_2022-01-01_2026-10-28.csv --collection ../ccx-forward-20261203`. #19와 통합한 사본에서 `--start 2026-10-29 --end 2026-12-04 --report ../ccx-forward-report.json` 추가 가능. 평가 기준시각은 manifest에서 가져오며 필요 봉이 없으면 거부, 미사용 상태는 미확인 유지.
- 기존 forward_window.py의 NaT 시작시각 무음 제외를 거부하도록 수정. test_forward_collect.py 6개, test_forward_window.py 1개 합성 검사 추가. 이번 원격 저장 시점에는 신규 CI/실제 엔진 통합/실제 신규 데이터/전체 로컬 회귀/프런트 검사는 미실행. 직접 git ls-remote 및 curl -I 재시도 모두 DNS 오류. 새 CI의 실제 결과는 후속 조회해 기록할 것.
- 공식 원본/정정/체크섬 https://github.com/binance/binance-public-data/blob/master/README.md 및 미래 참조/모의 성과 https://www.tradingview.com/pine-script-docs/concepts/strategies/ 확인. 신호 규칙/체결 상수/개인 DB/자동선/scripts/main/운영 배포 변경 없음. #18 Draft 유지. #19/#20 변경·병합 없음.
- 다음: 격리 연구 사본에서 실제 #19 엔진과 고정 표본의 동일 평가일 결과 대조, 신규 CI 확인, window의 matched_gap 및 거래 진단 연결. 실제 새 데이터 확보 전 독립 표본 검증 및 수익성은 미검증이다. 커밋 SHA는 #18 이력 참조.

## 2026-12-05 후속: 평가 기간과 결과 관찰 기간 분리

- main 00d7437, #18 db95fdb, #19 c0cd5c3, #20 dfd86db, 열린 #17~20 및 AGENTS.md 재확인. 기존 #19 평가기 소스와 동결 계획을 읽고 해당 파일은 수정하지 않았다.
- 신규 `backend/app/services/forward_window.py`: UTC 마감/연속성 확인, 워밍업과 평가일 및 최대 10개 후속 결과 봉을 분리. 발행 엔진에는 평가 마지막 날까지의 자료만 주고 모든 평가일 prefix 발행(방향/문구/다음 봉/참고/무효) 대조. 평가기간 내 신호와 양방향 무신호일만 집계, 미관찰 예정일은 따로 표시. 기존 #19 _context/_outcomes/_summarize/_simulate 재사용하도록 구현. 시작 무포지션, 종료 이후 신규 발행 제외, 후속 청산 허용, 동시 양방향 스킵, 중복 동일 방향은 오류, 청산 당일 마감부터 다음 시가 재진입 가능. 기존 비용·장벽 변경 없음. 명시된 as-of까지의 마감 자료가 누락되면 보고서를 만들지 않는 보수적 정책. 최소 10봉 워밍업은 경계 하한이지 전체 엔진 워밍업 충분성 보장이 아니며 실측은 동결된 2022년 시작 이력 전체를 사용해야 한다.
- 신규 `backend/tests/unit_signal_outcomes/test_forward_window.py`: 격리 사본에서 `PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v` 신규 합성 8개 통과. 로컬 git hash-object 소스/테스트 796548c0607483069256222fddec08c3da2547fd / 0a6a5cf6001a557628d44adaf8ae37bd3d5a3e0f 에 해당하는 원격 blob 확인. 체결 경계 검사는 합성 대역으로 위임/겹침을 확인한 것이며 실제 #19 엔진 호출, 전체 고정 표본 동등성, prefix 실측, 전체 회귀 및 프런트는 미실행. 어댑터는 #19가 같이 있는 격리 연구 사본에서만 실행 가능.
- 입력 manifest/원본 해시 검증 및 실행 CLI 연결, 실제 후속 자료, #19의 비교군 차이 matched_gap 및 비용 진단을 window 세그먼트에 연결하는 작업은 남았다. 기존 고정 보고서는 첫 10일 맥락 미상까지 포함하므로 비교할 때 동일한 평가일만 비교해야 한다. 날짜 파싱 NaT 거부 강화도 필요하다. 현재 준비 단계이며 미사용 여부/수익성 미검증. 숏 하락과 상승 둔화 경고는 별개라는 동결 규칙 유지.
- 직접 `git ls-remote https://github.com/MangBahMae/trading_app.git HEAD` 및 `curl -I --max-time 8 https://data.binance.vision/` 모두 DNS 실패. 공식 체결 가정 참고 https://www.tradingview.com/pine-script-docs/concepts/strategies/ . 실제 BTC 신규 데이터 미확보. 기존 신호, 자동선, scripts/, 개인 DB, main 및 운영 배포 변경 없음. #18 Draft 유지, #19/#20 자동 병합 금지.
- 다음: manifest 검증 CLI와 고정 표본의 동일 평가일 비교/실제 엔진 경계 통합 검사를 연결한다. 커밋은 #18의 Git 이력에서 확인한다.

## 2026-12-05 후속: 격리 공개 일봉 수집 CLI

- 최신 main 00d7437, #18 c99d3e1, #19 c0cd5c3, #20 dfd86db, 열린 #17~20 및 AGENTS.md 확인. #18 이전 c99d3e1의 CI run 47415357364 성공 상태 확인(이번 커밋 아님). #19/#20 및 다른 작업은 수정하지 않는다.
- 신규 `backend/app/services/forward_collect.py`: 기존 CSV 읽기 전용, 마지막 기존 일자의 원본 ZIP/CHECKSUM부터 다시 수집하여 겹침 OHLCV의 정확한 Decimal 일치 검사 후 병합. 명시적 --download 또는 --archive-dir 중 하나를 선택. 원본 ZIP/CHECKSUM, 수집/로컬 반입 관찰 시각, 출처 유형, 기존/병합 CSV SHA-256, 날짜별 해시 및 기준시각을 새 연구 폴더에 저장. 시간 문자열을 기존 fixture와 통일. 입력 검증 실패 시 출력 폴더를 만들지 않으며 기존 출력 폴더는 덮어쓰지 않는다. 저장 실패로 일부 파일이 남을 수 있어 마지막 manifest 및 해시 검증이 필요하다. 로컬 반입의 관찰 시각은 원래 다운로드 시각이 아니며 출처 및 미사용 여부를 인증하지 않는다. 기본값: 최대 신규 365일, 역사 CSV 8 MiB, 응답당 기존 64 KiB 제한, HTTPS timeout 15초. 자동 재시도/캐시/DB/주문 없음.
- 예시(저장소 루트 Git Bash, 인터넷 연결 가능한 환경, 새 출력 폴더 지정): `PYTHONPATH=backend python -m app.services.forward_collect --history backend/tests/fixtures/BTCUSDT_1d_2022-01-01_2026-10-28.csv --last 2026-12-03 --as-of 2026-12-04T00:00:00+00:00 --output ../ccx-forward-20261203 --download`. 12월 4일 UTC 봉은 이번 작업 시점에는 미마감이므로 제외. 오프라인은 --download 대신 --archive-dir <ZIP/CHECKSUM 폴더>. 파일 미게시/정정 또는 기존 CSV와 정확한 가격·거래량 불일치 시 중단하고 원인을 조사한다. 소수 오차를 임의 허용하지 않는다.
- 신규 `backend/tests/unit_signal_outcomes/test_forward_collect.py` 합성 6개: 정상 저장/해시/원본 보존/일관된 시간 형식, 겹침 불일치, 자료 누락, 출력 덮어쓰기 거부, 미마감/신규 없음, 크기 제한. 별도 컨테이너에서 기존 forward_archive.py의 blob a94048e1560d5d65368dbcd7bd4ef352a6aa1d6a와 신규 두 파일로 `PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v` 실행, 6개 통과. 신규 코드/테스트 blob 8e1874cd3d4094af1e15522cfa94c1351415abb1 / cb9d0ae7fa7e24be064f5193aadd1199434dfec6 로컬-원격 일치. 네트워크 다운로드 경로 실측, 전체 회귀, 프런트, 실데이터는 미실행.
- `git ls-remote https://github.com/MangBahMae/trading_app.git HEAD` 및 `curl -I --max-time 10 https://data.binance.vision/` 재시도 모두 DNS 실패. 공식 공개 자료 설명 https://github.com/binance/binance-public-data 및 체결/검증 방법 https://www.tradingview.com/pine-script-docs/concepts/strategies/ 재확인. 실제 새 가격 미확보. 기존 규칙, 자동선, 개인 DB, scripts/, main 및 배포 변경 없음. PR #18 Draft 유지.
- 다음: #19의 동결된 평가 코드에 일반 기간 어댑터를 독립 연구용으로 연결하고 시작 무포지션/워밍업/후속 관찰 기간 경계를 합성 및 고정 표본으로 검증한다. 실제 수집 성공 전 성과는 미검증. #19/#20 자동 병합 금지.

## 2026-12-05 후속: 미사용 데이터의 입력 무결성 기반

- 원격 main 00d7437, #18 8e036ce, #19 c0cd5c3, #20 dfd86db 및 열린 #17~20, AGENTS.md와 CANDLE_FORWARD_VALIDATION_PLAN.md 확인. #19의 기존 평가 모듈은 고정 fixture/AS_OF 전용이며 다른 브랜치 파일을 덮어쓰지 않는다.
- 신규 `backend/app/services/forward_archive.py`: 공식 BTCUSDT 현물 1d 일별 ZIP/CHECKSUM의 파일명·SHA-256·단일 CSV 12열/1행·UTC 마감·OHLCV 검증. 2025년부터 us, 그 이전 ms를 구분하고 기존 REST 형식의 밀리초 종료시각으로 정규화, 원본 종료시각/해시/URL/기준시각 메타데이터 반환. 기존 CSV와 날짜별 병합 시 OHLCV가 다른 겹침, 누락·중복·역순·범위 밖 날짜 거부. 체크섬은 무결성 확인이지 출처 인증이 아니며 URL은 기대 출처이다. 실제 다운로드 시 수집 시각 및 원본 파일을 별도 보존해야 한다. 일별 파일만 지원, 64 KiB 상한은 작성자가 설정한 방어 제한. 기존 고정 CSV 계약을 확인했다.
- 신규 `backend/tests/unit_signal_outcomes/test_forward_archive.py`: 별도 컨테이너의 두 신규 파일에서 `PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v` 실행, 신규 합성 10개 통과(전체 앱/기존 테스트 재실행 아님). 테스트는 메모리 ZIP만 사용. 로컬 blob 해시: 소스 a94048e1560d5d65368dbcd7bd4ef352a6aa1d6a, 테스트 0d3e5120b92095f68ba8534369e4f2f8d4df9f0a.
- 공식 자료 형식과 체크섬 참고: https://github.com/binance/binance-public-data/blob/master/README.md . 기존 아카이브가 사후 정정될 수 있으므로 해시를 고정한다. 직접 `git ls-remote https://github.com/MangBahMae/trading_app.git HEAD` 및 `curl -I --max-time 10 https://data.binance.vision/` 실행 모두 DNS 실패. 실제 새 가격을 다운로드/열람하지 않았으며 실데이터 입력 확인, 전체 회귀, 웹 검사, 후속 평가 미실행. 기존 규칙, 자동선, 개인 DB, scripts/, main 및 배포 변경 없음.
- 다음: 별도 다운로드/입력 CLI와 겹침 날짜 대조를 연결한다(원본 ZIP/CHECKSUM·수집 시각 기록, 기존 캐시/fixture 덮어쓰기 금지). 이후 #19 동결 코드의 일반 기간 어댑터에서 워밍업/평가일/후속 관찰봉을 분리하고 단일 포지션 거래 구간 경계 검사, 고정 표본 동등성 검사. 향후 시세가 아직 없거나 수집/개발 사용 여부가 불명확하면 독립 전진 검증으로 표시하지 않는다. PR #18 Draft 유지. #19 및 #20 수정/병합 금지.

## 2026-12-05 후속: 통합 CI 실측 결과와 후속 검증 계획

- main 00d7437, #18 4df705c, #19 c0cd5c3, #20 dfd86db, 열린 #17~20 및 AGENTS.md 확인. [CI run 47394095140](https://github.com/MangBahMae/trading_app/actions/runs/47394095140)에서 backend-test 성공(890 passed, 1 warning, 53.23s), frontend-build 성공(npm ci, npm run build), deploy skipped 확인. 이번에 로컬에서 다시 테스트한 것은 아니며 이번 CI에는 프런트 Vitest/별도 tsc 명령이 없다.
- backend job 145254860361 로그의 CCX_MATCHED_GAP_RESULT를 파싱하여 8개 행/24개 구간의 유효 반복 2,000/2,000 및 0 포함 확인. 원문 수치는 `research/results/candle_matched_gap_20261205.json`에 보존. n은 조건 비교 가능한 확정 표본 수. 단위 %p.

| 방향 | 봉 | 신호 n | 비교 n | 차이 | 15일 95% 구간 | 30일 95% 구간 | 60일 95% 구간 |
|---|---:|---:|---:|---:|---|---|---|
| long | 1 | 150 | 1550 | -3.08 | -10.44 ~ 4.16 | -10.19 ~ 4.41 | -10.99 ~ 4.75 |
| long | 3 | 149 | 1549 | -0.14 | -7.30 ~ 7.67 | -6.67 ~ 6.96 | -7.14 ~ 7.68 |
| long | 5 | 148 | 1548 | 3.95 | -3.44 ~ 11.43 | -3.25 ~ 11.97 | -1.90 ~ 10.63 |
| long | 10 | 147 | 1544 | -4.08 | -12.97 ~ 4.72 | -13.04 ~ 5.19 | -12.77 ~ 4.92 |
| short | 1 | 72 | 1087 | 2.12 | -8.82 ~ 13.89 | -8.74 ~ 13.46 | -9.56 ~ 13.17 |
| short | 3 | 72 | 1086 | 1.88 | -9.73 ~ 13.72 | -9.90 ~ 14.51 | -11.37 ~ 15.34 |
| short | 5 | 72 | 1085 | 1.66 | -8.87 ~ 12.23 | -10.63 ~ 12.85 | -11.69 ~ 15.50 |
| short | 10 | 71 | 911 | -0.15 | -11.87 ~ 10.76 | -14.04 ~ 11.07 | -13.90 ~ 13.54 |

- 모든 구간이 0을 포함. 5봉 롱 +3.95%p도 우위 입증 실패. 10봉 숏 -0.15%p는 하락 방향 기준이지 추세 막바지 전체의 판정은 아니다. 구간이 넓으므로 효과 없음 확정도 아니다. 고정 블록 탐색적 민감도이며 동시 구간·인과 검정·표본 외 검증 아님.
- `docs/CANDLE_FORWARD_VALIDATION_PLAN.md`에 기존 규칙 동결, 후속 과거 표본과 전진 관찰 구분, 자료 무결성 및 경계 규칙 기록. 180일은 작성자가 정한 연구 설계. 후속 가격 수집/일반 기간 어댑터 구현/실측 검증 미수행. 다음은 격리된 평가 어댑터와 경계 회귀 검사, 공개 자료 접근 확인. #20은 병합 금지, #19 및 자동선 작업은 수정하지 않는다.
- 이번 변경은 결과/계획 문서만이며 추가 로컬 앱 테스트 미실행. 기존 신호, scripts/, 개인 DB, main, 운영 서버 변경 없음.

## 2026-12-05 후속: 두 작업의 고정 표본 CI 재현 사본

- 최신 main 00d7437, #18 683882f, #19 c0cd5c3, 열린 #17~19 및 AGENTS.md 확인. #18 683882f의 기존 CI/CD 성공을 조회했다. #19와 #18은 공통 기준 3432f54 이후 분기되어 있으며 같은 파일을 다시 구현하지 않는다.
- 이번 컨테이너에서도 `git ls-remote https://github.com/MangBahMae/trading_app.git HEAD`는 DNS 실패, pandas 2.2.3 설치 확인. 실제 BTC 분석을 생략하지 않기 위해 기존 GitHub CI를 활용하는 별도 연구 사본 `research/matched-gap-ci-20261205` (dfd86dbb1886bda67b726c4405f5faa007f05af8)를 생성했다. #19 c0cd5c3 트리에 #18의 matched_gap.py, test_matched_gap.py, research/candle_matched_gap.py 3개 원본 blob을 추가하고, 별도 통합 테스트 `backend/tests/test_research_matched_gap_snapshot.py`와 `docs/MATCHED_GAP_RESEARCH_SNAPSHOT.md`를 추가했다. 기존 두 브랜치를 합치거나 수정하지 않았으며 원래 신호, scripts/, 개인 DB, main, 운영 서버는 변경하지 않았다.
- [연구 Draft PR #20 (병합 금지)](https://github.com/MangBahMae/trading_app/pull/20)에서 기존 main 대상 CI의 테스트/빌드만 실행한다. deploy workflow_dispatch는 호출하지 않았다. 통합 테스트는 기존 고정 표본 보고서와 모집단/가중치가 일치해야 8개 방향·기간과 15/30/60일 구간을 `CCX_MATCHED_GAP_RESULT=`로 CI 로그에 출력한다. 기존 CI 구성은 변경하지 않았다. CI run 47394095140 조회 시 in_progress. 이번 통합 테스트 결과, 실제 BTC 구간 숫자, 프런트 빌드는 아직 확인 전이며 로컬 전체 테스트도 미실행이다. 연구 사본은 배포/병합 후보가 아니다.
- 다음 실행: #20의 dfd86dbb CI 실행 상태와 backend-test 로그에서 CCX_MATCHED_GAP_RESULT를 확인하고, 결과와 유효 반복 수를 기록한다. 실패하면 원인을 연구 브랜치에서만 수정한다. 성공 여부와 관계없이 #20을 main에 병합하지 않는다. 이후 #18/#19에 실제 결과를 기록하고 사용자 확인 가능한 독립 검증 계획으로 넘어간다. 2026-10-29 이후 데이터가 미사용인지 아직 확인되지 않았으며 기존 표본 결과를 표본 외로 바꾸어 부르지 않는다.
- 방법론 참고 재확인: Politis & Romano (1994), https://doi.org/10.1080/01621459.1994.10476870 ; 본 구현은 비중첩 고정 블록 민감도 분석이지 stationary bootstrap 자체가 아니다. 규칙/블록 길이/seed는 기존과 동일하다.

## 2026-12-05 후속: 비교군 대비 적중률 차이의 불확실성

- 원격 main 00d7437, #18 head 3432f54, #19 head c0cd5c3(별도 작업), #17을 다시 확인했다. #19 최종 기록에서 실제 고정 표본의 비용 민감도 재검산까지 완료했음을 확인했다. 이번에는 중복 구현하지 않는다. 별도 자동 핵심선/최근선 작업 요청은 Codex 전용 작업으로 분리하고 해당 파일에 손대지 않는다.
- #19는 신호 적중률 자체의 블록 구간을 제공하지만 조건 비교군과의 차이의 표본 변동은 직접 계산하지 않았다. 이번에 `backend/app/services/matched_gap.py`를 추가했다. 동일 달력 블록의 신호와 비교군을 함께 재표집하고 층별 신호 수로 가중한 적중률 차이(%p)를 계산한다. 15/30/60일 블록 2,000회, seed 20261205. 최소 양쪽 유효 블록 각 5개, 유효 반복 90% 이상은 보수적 출력 제한용 실험 기본값이다. 원래 비교군 없는 층/미상/미확정은 제외하고 표본 수를 보존한다. 재표집에서 신호가 있는 층의 비교군이 사라지면 해당 반복을 버리고 유효 반복 수를 보고한다. 고정 비중첩 블록 민감도 분석이며 정식 인과 검정·독립 표본 외 검정·동시 신뢰구간이 아니다. 비정상 시장과 블록 경계 의존성의 한계가 남는다. 기본값은 이번 실데이터 결과를 보기 전에 정했다.
- `research/candle_matched_gap.py`는 #19의 고정 표본/맥락/방향 정의를 재사용하여 모든 1/3/5/10봉의 양방향 비교를 만들고 기존 API 집계와 모집단·가중치가 일치하지 않으면 중단한다. #19 코드와 같은 사본에 있을 때만 실제 실행 가능하다. 독립 연구 CLI이며 웹/API 변경은 없다.
- 로컬 별도 작업 사본에서 `PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v` 신규 합성 테스트 8개 통과. CLI 모의 어댑터의 일치·불일치 방어 검사도 통과. GitHub 직접 git ls-remote 재시도는 DNS 실패. 원격 파일 blob과 로컬 git hash-object를 대조해 저장. 실제 BTC 전체 입력의 새 차이 구간, 전체 앱 회귀, 프런트 빌드 및 미사용 데이터 검증은 미실행. 기존 신호, 개인 DB, scripts/, main, 배포 변경 없음.
- 방법론 참고: Politis & White (2004), Automatic Block-Length Selection for the Dependent Bootstrap, https://doi.org/10.1081/ETC-120028836 ; Politis & Romano (1994), https://doi.org/10.1080/01621459.1994.10476870 . 블록 길이와 시간 의존성의 중요성 참고이며 여기 구현이 stationary bootstrap이라는 뜻은 아니다. 기존 결과를 본 뒤 추가한 탐색적 진단이다.
- 다음: #19와 이 브랜치가 함께 존재하는 격리 작업 사본에서 `PYTHONPATH=backend python research/candle_matched_gap.py` 실행하고 8개 방향/기간의 점 추정, 세 블록 길이의 구간/유효 반복 수를 함께 보고한다. 이후 2026-10-29 이후 독립 데이터의 출처·마감·연속성·기존 개발 사용 여부를 확인하고 사전 규칙을 동결해 평가한다. 아직 자동선 조합의 유효성 검증이나 새 수익성 입증은 하지 않았다. #18과 #19의 Draft PR을 자동 병합하지 않는다. 관련 PR: https://github.com/MangBahMae/trading_app/pull/18 , https://github.com/MangBahMae/trading_app/pull/19 .

## 2026-12-05 후속 확인: 병렬 Codex 결과 및 비용 진단

- main은 00d7437, PR #18 작업 시작 head는 f108c92. 열린 PR #17(패널 순서), #18, #19를 확인했다. **PR #19는 별도 Codex 작업으로 이미 전수 관찰·API·UI·모의 체결을 구현했다.** head b51462f681b9e9e8704cdfb848f22a74df56dda7. https://github.com/MangBahMae/trading_app/pull/19
- #19 보고 기준 고정 BTC 일봉 1,762개(2022-01-01~2026-10-28), 롱 150·숏 72, 10봉 후 유의 상승 롱 62/147(42.2%), 유의 하락 숏 29/71(40.8%), 대응 비교군 46.3%/41.0%. 2% 손절·4% 목표·10봉 만기, 편도 수수료/슬리피지 각각 0.05% 가정의 청산 144건·54승(37.5%)·평균 -0.055%는 #19 보고 수치이며 이번 실행에서 독립 재현하지 않았다. 따라서 현재 긍정적 매매 우위를 입증하지 못했다.
- #19의 원본 코드/테스트/인수인계와 고정 골든 건수를 검토했다. 기존 작업과 중복하지 않기 위해 #19 파일은 수정하지 않았다. #18 f108c92의 PR CI 성공은 조회로 확인, #19 head의 push/pull_request 실행 조회는 빈 결과였다. #19 본문의 875개 pytest·108개 연구 회귀·타입 검사·빌드·브라우저 검증은 해당 작업의 보고이며 여기서 재실행하지 않았다.
- 이번 변경: backend/app/services/trade_diagnostics.py와 backend/tests/unit_signal_outcomes/test_trade_diagnostics.py. #19 fixed-daily-trades-v1 보고서에 독립적으로 적용할 비용 민감도(0/1/2배), profit factor, 평균 순수익/이익/손실, 최대 연속 손실, 실현 낙폭을 추가한다. 기존 체결 경로·손절/익절은 고정하고 비용만 변경한다. 입력의 기준 비용 손익을 재계산해 계약 오류와 겹치는 청산 경로를 거부한다. 미청산은 제외하며 손실 없는 profit factor는 null+상태로 표시한다. 낙폭은 고정 명목 100의 실현 손익 포인트 누적 기준이며 장중 계좌 MDD나 복리 수익률이 아니다.
- 실행: 별도 컨테이너에서 PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v → **25개 통과(기존 19, 신규 6)**. 원격 저장 전 로컬 파일 git hash-object와 원격 blob SHA 일치 확인. git ls-remote는 이번에도 github.com DNS 오류로 실패. 전체 앱 테스트, #19 실데이터와 진단 연결, 프런트 빌드 및 독립 표본 외 결과 미실행. 개인 DB·scripts·main·배포 변경 없음.
- 참고: TradingView Profit factor https://www.tradingview.com/support/solutions/43000681698-profit-factor/ 및 Strategy Report https://www.tradingview.com/support/solutions/43000764138-tradingview-strategy-report-how-to-start/ ; Bailey 등 (2017) https://doi.org/10.21314/jcf.2016.322 (동일 데이터 반복 최적화의 위험). 성과 지표와 과적합 경고의 근거이지 현 전략의 투자 성과 근거가 아니다.
- 다음: #19를 사용자 승인 없이 병합하지 말고 최신 PR 상태를 먼저 확인. 병렬 작업의 변경이 전용 브랜치에 들어오기 전에는 동일 파일에 재구현하지 않는다. #19의 보고서 객체를 사용해 build_diagnostics(report)를 실제로 호출하고 비용 민감도/실현 낙폭을 독립 재현할 검증 경로를 마련한다. 이후 API/화면 연결을 검토하고, 2026-10-29 이후 별도 마감 데이터가 진짜 미사용인지 확인한 뒤 규칙 동결·전진 검증한다. 데이터 공급 경로가 없으면 미검증 상태 유지. 기존 표본에서 결과를 보고 손절/익절을 최적화하지 않는다.
- 작업 링크: https://github.com/MangBahMae/trading_app/pull/18 (Draft 유지). 이번 커밋의 SHA는 PR과 Git 이력에서 확인한다.

# CoinCloudX 방향성 검증·화면 개선 인수인계

## 최신 사용자 의도 (2026-12-05 KST)

사용자는 추가 명령 없이 개발을 이어가되 먼저 다음을 검증하기를 원한다.

> 캔들 롱이 나온 뒤에는 상승 추세가 이어지는지, 숏이 나오면 추세 막바지인지.

현재 해석: 롱은 상승 시작/재개, 숏은 **상승 추세** 약화·막바지 경고다. 숏 경고의 유효성과 실제 숏 포지션 수익은 별개다. 이 해석이 기존 규칙과 충돌하면 구체적인 사례로 알린다. 추세 종료와 단순한 상승 속도 둔화도 별도 관찰한다.

1차: 신호 이후 방향·경로 관찰 → 2차: 추세 맥락·비교군·원자료와 연결한 웹 표시 → 3차: 사전 고정된 진입/손절/익절/비용 규칙의 매매 성과 검증.

## 기준 코드와 보존 범위

- 시작 시 확인한 GitHub main: `00d743770600849eb660daa455023971eb013c42`.
- 작업 브랜치: `feat/strategy-validation-ux`. 다음 실행은 main·해당 브랜치·열린 PR를 다시 조회한다.
- root AGENTS.md와 README.md, candle_patterns.py 상단 규칙, deploy.yml을 확인했다.
- 기존 일봉·주봉 탐지/후보 생성 조건은 바꾸지 않았다. 신호 건수·발행일 변화는 의도하지 않았다.
- scripts/, 구형 Streamlit, 개인 DB, 다른 작업 브랜치를 수정하지 않는다.
- 실제 주문, 거래소 키 연결, main 자동 병합, 운영 배포는 하지 않는다.

## 이번 실행에서 실제 구현한 것

`backend/app/services/signal_outcomes.py`

- 외부 라이브러리/DB/네트워크 없이 동작하는 UTC 일봉 사후 가격 관찰 함수.
- 신호 실제 발행 봉을 입력받고 이후 1/3/5/10봉을 따로 관찰한다. 신호봉 내부 움직임은 이후 성과에서 제외한다.
- 신호봉 종가 대비 변화와 다음 봉 시가 대비 변화를 분리한다. 다음 시가는 관찰 기준일 뿐 실제 체결을 보장하지 않는다.
- 이후 고가/저가의 유리·불리 변동폭, 첫 고가/저가 발생 봉을 반환한다. 같은 봉 내부 순서는 추정하지 않는다.
- 기간 종가가 중립 구간으로 돌아온 것과 구간 전체가 그 안에 있었던 것을 분리한다.
- 중립 임계값은 호출자가 사전 지정하며 메타데이터에 남긴다. 합성 테스트의 1%는 실전 최적값이나 권고가 아니다.
- 기간 미마감은 pending, 마감됐어야 할 시세의 누락은 missing_data다. 두 상태 모두 성과 숫자를 반환하지 않는다.
- 중복/역순 날짜, 잘못된 OHLC/숫자, 시간대 없는 기준시각, 미마감 신호봉을 거부한다.
- 결과는 `price_observation_not_trading_performance`로 표시한다. 승률·추세 종료 적중률을 생성하지 않는다.

`backend/tests/unit_signal_outcomes/test_signal_outcomes.py`

- 합성 단위 검사 19개. 롱·숏 방향, 갭, 신호봉 제외, 중립 경계, 왕복 변동, 마감/결측, 이후 자료 추가 불변성, 시간대, 잘못된 입력, JSON 직렬화를 검사한다.

## 실제 실행과 결과

검증 환경: 별도 작업 컨테이너. 사용자의 데스크톱/노트북이 아니다.

```sh
PYTHONPATH=backend python -m unittest discover -s backend/tests/unit_signal_outcomes -v
```

결과: **19 tests, OK**. 이는 새 순수 함수의 합성 단위 검사이며 전체 앱 회귀 테스트 통과를 뜻하지 않는다.

전체 저장소 복제를 위해 `git ls-remote https://github.com/MangBahMae/trading_app.git HEAD`를 시도했으나 이 컨테이너에서 `Could not resolve host: github.com`으로 실패했다. GitHub 연결 도구를 통한 읽기/쓰기는 별도 경로로 사용했다. 이 문제를 사용자 PC의 장애로 해석하지 않는다.

## 아직 하지 않은 것 / 제한

- 기존 캔들 신호 엔진·고정 BTCUSDT CSV와의 어댑터 연결 및 전수 실행.
- 실제 BTC 신호 적중률/매매 승률 산출. **현재 실데이터 성과 수치 없음.**
- 이전 추세를 포함한 상승 종료/둔화 판정, 상승 지속 여부의 다중 지표 검증.
- 신호 없음 비교군, 추세·변동성 조건 비교군, 겹친 관찰 구간의 묶음 분석과 불확실성 추정.
- API·프런트 연결, 화면 개선, 프런트 타입 검사/테스트/빌드.
- 전체 백엔드 회귀 테스트. PR CI 결과를 별도 확인하고 로컬 검사와 혼동하지 않는다.
- 실제 체결·수수료·슬리피지·펀딩·레버리지·청산 모델 및 수익성 검증.

## 다음 실행의 구체적 우선순위

1. 최신 refs/열린 PR를 읽고 이 브랜치에서 이어간다. 기존 main 변경을 덮어쓰지 않는다. 기존 파일을 바꾸기 전 현재 내용을 조회한다.
2. 고정 일봉과 candle_patterns 엔진의 유효 후보/무효/참고 데이터를 연결한다. `(다음 봉)` 신호는 원래 고점 날짜가 아니라 **실제 발행 날짜**에서 평가한다. 동시 롱·숏은 각 방향으로 별도 보존한다.
3. 결과 보기 전에 평가 규칙을 기록한다. 1/3/5/10봉의 동일 기간을 모든 사례에 적용하고, 성공한 기간만 골라 전체 적중률이라고 하지 않는다. 중립 임계값은 당시까지의 변동성 등을 사용해 사전 정의하되 탐색/최적화를 했다면 공개한다.
4. 숏은 이전 상승이 실제 있었는지부터 별도 표시한다. 이후 상승 지속·둔화·중립 종가·실제 하락을 구분한다. 종가 중립이나 이후 한 번의 하락만으로 추세 종료 적중이라고 하지 않는다. 신호 이후 추가 상승폭과 반전까지 지연을 함께 확인한다.
5. 전체 신호 및 동일 조건 비교군을 집계한다. 겹친 구간을 독립 거래로 세지 않는다. 기존 개발에 사용한 데이터는 탐색적 검증이며 새 표본 외 검증이 아니다. 미래 값은 결과 라벨링에만 사용한다.
6. 웹에 실제 집계와 근거 차트를 연결한다. 표본 수/기간/미확정/비교군/검증 수준을 함께 표시하고 신호 유효성과 매매 승률을 분리한다. 비어 있으면 가짜 예시 수치 대신 미검증 상태를 표시한다.
7. 위 단계가 확인된 후 거래 규칙을 고정하여 비용 후 성과와 시간순 검증을 추가한다.

단위별로 테스트·실패·미실행을 기록하고 한국어 커밋으로 전용 브랜치와 Draft PR에 남긴다. 다음 기기는 원격 브랜치를 fetch한 뒤 미커밋 작업/개인 DB를 보존하면서 이어간다.

## 방법론 참고

- TradingView 공식 Strategies 문서: https://www.tradingview.com/pine-script-docs/concepts/strategies/ — 다음 거래 가능한 시점, 비용, 미래 참조와 가상 성과의 한계 확인용. 이 문서가 CoinCloudX 신호의 수익성을 보증하지 않는다.
- Lo, Mamaysky, Wang (2000), Foundations of Technical Analysis: https://www.nber.org/papers/w7613 — 패턴 이후 수익 분포를 무조건부 분포와 비교하는 연구 설계 참고. 주식 연구 결과를 BTC 효과의 근거로 전용하지 않는다.

커뮤니티 전략 조사는 아직 수행하지 않았다. 향후 공개 원문·작성일·규칙·검증 가능성을 기록하고 홍보 승률을 실측 성과와 섞지 않는다.
