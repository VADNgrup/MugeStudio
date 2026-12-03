from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status_code: int, error_code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message


def json_data(data: Any, status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"data": data})


def json_error(status_code: int, error_code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": message,
            "errorCode": error_code,
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return json_error(exc.status_code, exc.error_code, exc.message)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code == 404:
            detail = (
                exc.detail
                if isinstance(exc.detail, str) and exc.detail != "Not Found"
                else f"Route not found: {request.method} {request.url.path}"
            )
            return json_error(404, "NOT_FOUND", detail)
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        return json_error(exc.status_code, "HTTP_ERROR", message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else None
        if first:
            loc = ".".join(str(part) for part in first.get("loc", []))
            msg = f"Invalid request ({loc}): {first.get('msg', 'validation error')}"
        else:
            msg = "Invalid request payload"
        return json_error(422, "VALIDATION_ERROR", msg)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return json_error(500, "INTERNAL_SERVER_ERROR", "Unexpected server error")
