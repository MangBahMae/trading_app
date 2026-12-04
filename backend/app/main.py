"""FastAPI 앱 진입점.

Streamlit -> React 마이그레이션. 1단계(포지션 사이징 계산기)에 이어 2단계에서
신호 스캐너(차트+신호 패널) API를 추가했다 - scripts/pipeline.py 및 그 의존
모듈들을 app/services/에 그대로 이식(계산 로직 무변경, 회귀 테스트로 검증
완료 - backend/tests/test_regression_pipeline.py).

기능 2(매매 계획/기록, Phase 2-1)는 Streamlit 버전 자체가 없던 신규 기능이라
처음부터 이 스택에 직접 구현했다 (data/trades.db, backend/app/services/trades.py).
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import breakout_retest, chart_structure, dashboard, lines, market_state, position_sizing, trades, rapid_drop, rise_response
from app.routers import candle_validation, unified_signals

app = FastAPI(title="trading_app API", version="0.1.0")

# 로컬 개발 중 Vite 기본 포트(5173)에서의 호출을 허용한다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(position_sizing.router)
app.include_router(dashboard.router)
app.include_router(lines.router)
app.include_router(trades.router)
app.include_router(market_state.router)
app.include_router(rapid_drop.router)
app.include_router(rise_response.router)
app.include_router(breakout_retest.router)
app.include_router(chart_structure.router)
app.include_router(unified_signals.router)
app.include_router(candle_validation.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
