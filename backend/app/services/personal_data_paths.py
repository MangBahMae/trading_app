"""시세 캐시와 독립적으로, 한 기기에서 짝지어 쓰는 도형·매매 DB와 이력의 위치."""
import os
from pathlib import Path


def personal_directory() -> Path:
    configured = os.environ.get("CCX_PERSONAL_DATA_DIR")
    if not configured:
        return Path(__file__).resolve().parents[3] / "data"
    directory = Path(configured)
    if not directory.is_absolute():
        raise ValueError("CCX_PERSONAL_DATA_DIR에는 개인 데이터 폴더의 절대 경로가 필요합니다.")
    return directory
