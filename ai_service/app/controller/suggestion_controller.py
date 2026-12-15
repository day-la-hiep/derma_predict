import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError

from app.controller.diagnosis_controller import get_access_claims, read_images, require_user
from app.deps import get_conversation_client, get_knowledge_client
from app.dto.suggestion import SuggestionInput
from app.flows.suggestion import run_suggestion, save_suggestion

router = APIRouter(prefix="/api/v1/patient/suggestion", dependencies=[Depends(require_user)])


@router.post("")
async def suggest(request: Request, data: str = Form(...), images: list[UploadFile] = File(default=[])) -> dict:
    try:
        body = SuggestionInput.model_validate_json(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Dữ kiện không hợp lệ.") from exc
    has_facts = body.sites or body.lesions or body.colors or body.symptoms or body.description.strip()
    if not has_facts and not images:
        raise HTTPException(status_code=422, detail="Hãy chọn ít nhất một biểu hiện, mô tả hoặc gửi ảnh.")
    checked = await read_images(images)
    try:
        result = await run_suggestion(body, checked, get_knowledge_client())
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Chưa tra được dịch vụ tri thức, vui lòng thử lại.") from exc
    try:
        user_id = get_access_claims(request)["sub"]
        return {"data": await save_suggestion(body, user_id, result, get_conversation_client())}
    except httpx.HTTPStatusError as exc:
        detail = exc.response.json().get("detail") or "Không ghi được gợi ý vào hội thoại."
        raise HTTPException(status_code=exc.response.status_code, detail=detail) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Không ghi được gợi ý vào hội thoại, vui lòng thử lại.") from exc
