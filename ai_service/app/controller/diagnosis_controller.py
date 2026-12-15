import logging
from io import BytesIO

from PIL import Image, UnidentifiedImageError
import jwt
import httpx
from derma_shared.errors import AuthenticationError, ForbiddenError
from derma_shared.security import decode_token
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

from app.config.settings import settings
from app.deps import get_knowledge_client
from app.dto.diagnosis import DiagnosisInput, DiagnosisReportInput, PredictInput
from app.dto.diagnosis_image import DiagnosisImage
from app.flows.prediction import run_diagnosis
from app.flows.report import generate_diagnosis_report
from app.flows.images import classify_diagnosis_images


def get_access_claims(request: Request) -> dict:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise AuthenticationError("Yêu cầu đăng nhập.")
    try:
        claims = decode_token(auth.removeprefix("Bearer ").strip())
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Access token không hợp lệ hoặc hết hạn.") from exc
    if claims.get("type") != "access" or not claims.get("sub"):
        raise AuthenticationError("Token không phải access token.")
    return claims


def require_user(request: Request) -> None:
    get_access_claims(request)


def require_doctor(request: Request) -> None:
    claims = get_access_claims(request)
    if claims.get("role") not in ("doctor", "admin"):
        raise ForbiddenError("Chỉ bác sĩ hoặc quản trị viên được dùng chức năng này.")


logger = logging.getLogger(__name__)


async def read_images(images: list[UploadFile]) -> list[DiagnosisImage]:
    if len(images) > 3:
        raise HTTPException(status_code=422, detail="Chọn tối đa 3 ảnh.")
    checked = []
    for upload in images:
        try:
            data = await upload.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Mỗi ảnh tối đa 10 MB.")
            with Image.open(BytesIO(data)) as image:
                if image.format not in ("JPEG", "PNG", "WEBP"):
                    raise HTTPException(status_code=422, detail="Chỉ nhận ảnh JPEG, PNG hoặc WebP.")
                image.verify()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise HTTPException(status_code=422, detail="Ảnh không hợp lệ hoặc không đọc được.") from exc
        finally:
            await upload.close()
        checked.append(DiagnosisImage(name=upload.filename or "Ảnh tổn thương", data=data))
    return checked

router = APIRouter(prefix="/api/v1/doctor/diagnosis", dependencies=[Depends(require_doctor)])


@router.post("/predict")
async def predict(body: PredictInput) -> dict:
    form = DiagnosisInput.model_validate(body.model_dump(exclude={"cnn_scores"}))
    try:
        return {"data": await run_diagnosis(form, get_knowledge_client(), body.cnn_scores)}
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Chưa tra được dịch vụ tri thức, vui lòng thử lại.") from exc


@router.post("/report")
async def report(body: DiagnosisReportInput) -> dict:
    try:
        return {"data": await generate_diagnosis_report(body, get_knowledge_client())}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Không tạo được báo cáo cho bệnh %s", body.disease_id)
        raise HTTPException(status_code=502, detail="Chưa tạo được báo cáo, vui lòng thử lại.") from exc


@router.post("/classify-images")
async def classify_images(images: list[UploadFile] = File(...), model: str | None = Form(None)) -> dict:
    if model and model not in settings.SKIN_CNN_MODELS:
        raise HTTPException(status_code=422, detail="Mô hình CNN không hợp lệ.")
    if not images:
        raise HTTPException(status_code=422, detail="Chọn từ 1 đến 3 ảnh.")
    checked = await read_images(images)
    return {"data": await classify_diagnosis_images(checked, model)}
