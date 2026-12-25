"""Uvicorn entrypoint.

Database, Redis, scheduler and WebSocket cleanup all live in the app lifespan
(src/main.py); uvicorn already turns SIGTERM/SIGINT into a graceful shutdown.
"""

import uvicorn

from src.config.settings import get_settings
from src.utils.logger import configure_logging


def main() -> None:
    configure_logging()
    uvicorn.run(
        "src.main:app",
        host="0.0.0.0",
        port=get_settings().port,
        timeout_graceful_shutdown=30,
        log_level="info",
    )


if __name__ == "__main__":
    main()
