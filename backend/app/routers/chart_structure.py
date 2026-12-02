"""선택한 UTC 마감 일봉의 더블바텀·저점 재시도 실험 API."""
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.services import chart_structure

router = APIRouter(prefix='/api', tags=['chart-structure-experiment'])


@router.get('/chart-structure')
def get_chart_structure(day: date = Query(..., alias='date')) -> dict:
    try:
        return chart_structure.response_for_date(day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
