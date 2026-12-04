"""고정 BTCUSDT 일봉에 한정한 읽기 전용 검증 API."""
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse

from app.services.candle_validation import get_observation_report
from app.services.candle_validation_trades import get_trade_report

router = APIRouter(prefix="/api", tags=["candle-validation"])


@lru_cache(maxsize=1)
def _report_bytes() -> bytes:
    # 기준 CSV와 규칙이 버전 관리되므로 프로세스 내에서 같은 근거 자료를 재사용한다.
    return JSONResponse({
        "observations": get_observation_report(),
        "trades": get_trade_report(),
    }).body


@router.get("/candle-validation", response_class=JSONResponse)
def get_candle_validation() -> Response:
    """전수 방향 관찰과 고정 매매 규칙의 비용 후 결과를 함께 제공한다."""
    try:
        report = _report_bytes()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="고정 일봉 검증 자료를 확인할 수 없습니다.") from exc
    return Response(report, media_type="application/json")
