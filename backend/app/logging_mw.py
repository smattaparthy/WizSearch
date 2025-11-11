import time
import logging
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("wizsearch")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log all requests with timing information."""

    async def dispatch(self, request: Request, call_next):
        start = time.time()

        try:
            response = await call_next(request)
            duration = (time.time() - start) * 1000

            logger.info(
                f"{request.method} {request.url.path} "
                f"{response.status_code} {duration:.1f}ms"
            )

            return response
        except Exception as e:
            duration = (time.time() - start) * 1000
            logger.error(
                f"{request.method} {request.url.path} "
                f"ERROR {duration:.1f}ms: {str(e)}"
            )
            raise
