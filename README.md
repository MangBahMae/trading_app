# CoinCloudX

BTCUSDT 마감 일봉을 선택하면 오른쪽 패널에 당시의 시장 상태와 대표 판단, 주의사항이 표시된다. 서로 다른 롱·숏 근거가 살아 있는 날에는 양쪽 이유를 함께 보여준다. 주봉에서는 기존 주봉 차트와 주봉 신호를 사용한다.

## Windows에서 사용

저장소 루트에서 `.\tools\observe.cmd`를 실행한다. 백엔드와 프런트가 준비되면 [관찰 화면](http://127.0.0.1:5173/?view=observation)이 열린다. 같은 터미널에서 **Ctrl+C**를 누르면 두 서버가 종료된다.

처음 설치할 때는 Python 3.13과 Node.js 24를 준비한다. 검증한 빌드 환경은 Python 3.13.7, Node 24.15.0이다.

```powershell
py -3.13 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm.cmd --prefix frontend ci
.\tools\observe.cmd
```

휴대용 Node를 쓰려면 `--node "C:\Tools\node.exe"`를 추가한다. 8000 또는 5173 포트가 사용 중이면 실행기가 중단하고 해당 포트를 알려준다. [백엔드 상태](http://127.0.0.1:8000/health)에서 서버를 확인할 수 있다.

실행기는 백엔드 프로세스에 `CCX_ENABLE_UNIFIED_SIGNALS=1`(통합 조회), `CCX_ENABLE_BREAKOUT_RETEST=1`(이후 도형 편집 이력), `CCX_ENABLE_ROUNDED_STRUCTURE=1`(둥근 구조), `CCX_ENABLE_SIGNAL_CONTEXT_EXPLANATIONS=1`(확장 근거)을 지정한다. 기록은 개별 패널의 표시 여부와 독립적이다. 사용 URL의 `?view=observation`은 일봉 통합 패널을 열어 준다. 기본 URL과 전역 실험 기본값은 OFF다.

## 차트 읽기

일봉 관찰 화면에서 **구조 보기**를 켜면 더블·트리플의 각 바닥 아래, 각 천장 위에 빨간 곡선이 따로 나타난다. 둥근 바닥·천장은 탐지된 형성 구간 전체를 한 곡선으로 표시한다. 빨간 곡선은 시험 구간을 읽기 위한 주석이다. 회색 넥라인과 확인·재시험 기호에서 실제 기준 가격을 확인할 수 있다. **판정 근거와 원본 사건 → 차트에서 보기**로 사건을 고르고 차트 왼쪽 아래 **구간 확대**를 누르면 시간축과 가격축이 그 구간에 맞춰진다. **넥라인 보기**로 가격선을 켜고 끄며, 개별 실험 도구는 **실험 패널**에서 연다. 관찰 실행기는 `CCX_ENABLE_STRUCTURE_OVERLAYS=1`을 사용하며 직접 실행할 때의 기본값은 OFF다. [구조별 화면과 검증 기록](research/structure_overlays/HANDOFF.md)

관찰 실행기는 `CCX_ENABLE_DECISION_GUIDANCE=1`로 현재 단계의 다음 확인 조건을 표시한다. 직접 백엔드를 실행할 때 이 플래그의 기본값은 OFF다. 같은 통합 조회에서 이 값만 0으로 바꾸고 서버를 재시작하면 기존 응답과 비교할 수 있다.

일봉의 **상승 장악형**은 직전 음봉과 현재 양봉의 몸통으로 확인한다. 관찰 실행기는 `CCX_ENABLE_DAILY_BULLISH_ENGULFING=1`로 모양 참고, 실제 지지 반응 관찰, 기존 롱 후보의 추가 근거를 구분해 표시한다. 직접 실행할 때의 기본값은 OFF다. 상세에서 두 마감봉의 가격과 당시 지지 원본을 확인할 수 있다. [초기 실험 기준과 고정 일봉 검증](research/daily_bullish_engulfing/HANDOFF.md)

충돌일에는 롱과 숏 각각이 관찰·구조 확인·후보 중 어느 단계에 있는지 확인한다. 원본 상세에는 선택한 마감봉에서 알 수 있었던 가격 경계, 봉 순서, 마지막 허용일, 해제 조건이 출처별로 표시된다. 추세선과 EMA는 표시된 날짜의 값이며 후속 봉에서 다시 계산한다. [원본별 안내 규칙과 검증 결과](research/decision_guidance/HANDOFF.md)

패널 상단에서 선택한 UTC 마감일, 시장 상태, 대표 판단, 신규·유지·종료 상태와 주의사항을 읽는다. **판정 근거와 원본 사건**을 펼치면 기준 가격, 최초 발생일, 확인된 재시험일, 무효 조건, 원본 기한과 ID가 보인다. 이력이 없거나 의존 자료를 읽지 못하면 화면에 이유가 나온다. 고정 기한이 없는 원본은 그 사실을 표시한다.

| 요소 | 구현 위치 · 통합에서 쓰는 근거 | 일봉 API·상세 연결 및 검증 |
|---|---|---|
| 지지·저항선 | `rise_support`, `breakout_retest`의 수평선 위치와 종가 이탈·회복, 후속 재시험 | `context.levels`에 가격·위치·접촉 OHLC, `signals`에 원본 사건. 합성 수평선 재시험·후보 유지 검사 |
| 지지·저항 존 | `zone_signals`의 기간·상하단·접촉·스윕과 버전별 최초 관찰 | 위치 상세와 캔들 반응. 관찰 전날 종가로 새 존의 이탈이 생기지 않는 사례 검사 |
| 추세선 | `rise_support`, `breakout_retest`가 이용하는 두 점과 해당 날짜의 투영 가격 | 선 위·아래 위치 및 원본 사건. 등록 전·새 버전 이전·별도 봉 재시험을 합성으로 검증 |
| 차트 구조 | `chart_structure`, `double_top`, `triple_structure`, `rounded_structure`의 관찰·경계 확인·후속 재시험 | 더블·트리플·둥근 구조 출처와 실제 재시험일. 둥근 구조는 형성 시작일·최초 탐지일·4구간·발행 당시 종가를 보존 |
| 기울기 | `ccx_rapid_drop`의 최근·직전 종가 로그 기울기와 `rise_market`이 이미 확정한 고점·저점 쌍 | 속도·둔화 및 `context.swing_slopes`의 USDT/봉, 기준점·확정일. 후속 봉 전에는 근거가 생기지 않는지 검사 |
| 캔들패턴 | `candle_patterns`의 일봉 도지·망치형·역망치형과 `pipeline.daily_candle_signals`의 매물소진·장악형 하락 | 해당일의 존 접촉·후보 방향과 비교. 장악형의 시세분출 필터 보존. 주봉 양방향 장악형은 주봉 전용 규칙 |
| 거래량 | 급락 엔진의 직전 봉 평균 대비 배수, 장대봉·거래량에 근거한 자동 지지 | 거래량 배수·결측 표시. 기준 생성과 실제 가격 반응 후 후보를 구분해 검사 |
| EMA20·50·200 | `unified_context`의 종가 위치와 방향, `rise_support`의 EMA50·200 접촉·거부 | EMA 값·방향과 반대 근거. 배열만으로 후보가 생성되지 않는 회귀 검사 |

모든 행은 같은 `GET /api/unified-signals?date=YYYY-MM-DD` 응답과 일봉 통합 패널로 연결된다. 확장 근거에는 가장 가까운 위·아래 경계의 출처와 종가 대비 USDT·% 거리, 기울기 가속·둔화·전환, 당일 거래량의 비교 기준이 표시된다. 대표 판단은 원본 사건의 활성 상태·단계·방향과 연결 ID를 사용한다. 실가격에서 당시 실제 도형 이력을 확보하지 못한 기간은 검증 자료 부족이다. 새 종목·시간봉, 모의계좌·자동주문, 수익률 최적화는 범위 밖이다. [둥근 구조의 관찰·확인 기준과 재현 방법](research/plan_completion/HANDOFF.md)

## 개인 데이터 백업과 복원

기본 개인 파일은 `data/merged/manual_lines.db`, `data/trades.db`, `data/rapid_drop_support_versions.jsonl`이다. 없는 선택 파일은 백업 목록에 부재로 기록한다. 앱과 다른 쓰기 프로그램을 종료하고, **저장소 밖의 비공개 폴더**를 사용한다. 가격 캐시는 다시 받을 수 있다.

```powershell
$copy = Join-Path $env:USERPROFILE ("CoinCloudX-backup-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
.\backend\.venv\Scripts\python.exe tools\personal_backup.py backup $copy
```

백업은 실행 환경의 개인 경로를 따르므로 별도 경로를 사용했다면 같은 설정으로 실행한다. 결과 폴더를 비공개 경로로 옮긴 뒤 새 기기에서 아래처럼 복원한다. `$copy`에는 이동한 **백업 폴더**, `$restored`에는 **아직 없는 폴더**를 지정한다.

```powershell
$restored = Join-Path $env:USERPROFILE ("CoinCloudX-data-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
.\backend\.venv\Scripts\python.exe tools\personal_backup.py restore $copy $restored
if ($LASTEXITCODE -ne 0) { throw '복원을 중단했습니다. 원본과 백업 목록을 확인하세요.' }
$env:CCX_PERSONAL_DATA_DIR = $restored
Remove-Item Env:\CCX_RAPID_DROP_SUPPORT_HISTORY -ErrorAction SilentlyContinue
.\tools\observe.cmd
```

복사 전후 SHA-256, SQLite 무결성, 도형 이력의 연결 해시를 대조한다. 잠금·손상·빠진 파일·이미 있는 대상이면 중단한다. 위 환경변수 제거는 현재 터미널에 남은 **이력 경로 지정**을 해제해 복원된 도형 DB와 같은 묶음의 이력을 사용한다. 이후 실행하는 터미널에도 같은 `CCX_PERSONAL_DATA_DIR` 절대 경로를 지정한다. 새 편집은 실제 관찰 시점부터 누적된다.

## 코드 동기화와 배포

이 PC와 다음 기기의 코드 기준은 GitHub `main`이다. 기존 폴더에서 `git fetch origin` 후 미커밋 작업·다른 worktree·로컬 전용 커밋·추적된 도형 DB의 전환 전후 차이를 확인한다. 안전할 때만 `git switch main` 후 `git pull --ff-only origin main`을 실행한다. 차이가 있으면 새 경로에 복제하고 개인 파일은 위의 별도 절차로 옮긴다. [기기 전환 확인 명령](research/mvp_stabilization/HANDOFF.md#다음-기기에서-시작)

운영 배포는 승인한 전체 SHA와 접근 통제가 준비된 기존 EC2의 수동 절차를 사용한다. [서버 반영·복구 안내](deploy/README.md) · [실제 시세·합성 자료 검증 기록](research/mvp_stabilization/HANDOFF.md)
