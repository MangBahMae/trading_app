"""BTCUSDT 마감 일봉의 통합 판단을 조회한다."""
from datetime import date

from fastapi import APIRouter, Query

from app.services import unified_signals

router = APIRouter(prefix='/api', tags=['unified-signals'])


@router.get('/unified-signals')
def get_unified_signals(day: date = Query(..., alias='date')) -> dict:
    return unified_signals.response_for_date(day)
