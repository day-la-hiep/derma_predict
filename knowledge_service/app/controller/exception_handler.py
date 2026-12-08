from derma_shared.errors import AppError, NotFoundError
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


def build_error_response(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    detail = f"Không tìm thấy: {exc}" if isinstance(exc, NotFoundError) else str(exc)
    return build_error_response(exc.status_code, detail)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)  # pyright: ignore[reportArgumentType]
