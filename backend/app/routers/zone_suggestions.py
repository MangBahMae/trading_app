"""제안 존(앱이 미리 그려 보여주는 존)의 저장/지우기 API 라우터. 제안 목록은 GET /api/dashboard의 zone_suggestions로 내려준다."""
from fastapi import APIRouter

from app.schemas.dashboard import LineIdResponse, ZoneRequest
from app.services import dashboard as svc

router = APIRouter(prefix="/api/zone-suggestions", tags=["zone-suggestions"])


@router.post("/save", response_model=LineIdResponse)
def save(payload: ZoneRequest) -> LineIdResponse:
    return LineIdResponse(id=svc.save_zone_suggestion(payload.model_dump()))


@router.post("/dismiss")
def dismiss(payload: ZoneRequest) -> dict:
    svc.dismiss_zone_suggestion(payload.model_dump())
    return {"ok": True}


@router.get("/history")
def history() -> dict:
    """저장하거나 지운 제안과 지금 있는 선/존. 나중에 규칙을 고칠 때 꺼내 보는 용도라 화면에는 쓰지 않는다."""
    return svc.get_zone_suggestion_history()
