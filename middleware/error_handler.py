"""Global error handler middleware — converts all unhandled exceptions to
structured JSON responses. No stack traces are ever exposed to clients."""
import logging
import traceback

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from services.file_upload import FileValidationError
from services.gsheets_connector import SheetsError
from services.s3_connector import S3Error

logger = logging.getLogger("daa.error_handler")


class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            response = await call_next(request)
            return response

        except FileValidationError as exc:
            logger.warning("File validation error: %s", exc.error)
            return JSONResponse(
                status_code=422,
                content={"error": exc.error, "action": exc.action},
            )

        except SheetsError as exc:
            logger.warning("Google Sheets error: %s", exc.error)
            return JSONResponse(
                status_code=502,
                content={"error": exc.error, "action": exc.action},
            )

        except S3Error as exc:
            logger.warning("S3 error: %s", exc.error)
            return JSONResponse(
                status_code=502,
                content={"error": exc.error, "action": exc.action},
            )

        except Exception as exc:
            # Log full traceback server-side only
            logger.error("Unhandled exception:\n%s", traceback.format_exc())
            return JSONResponse(
                status_code=500,
                content={
                    "error": "An unexpected server error occurred.",
                    "action": "Please try your request again. If the problem persists, contact support.",
                },
            )
