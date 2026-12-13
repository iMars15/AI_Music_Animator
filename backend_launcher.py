"""Frozen backend entry point used by the Windows desktop build."""

import os

import uvicorn

from backend.api import app


if __name__ == "__main__":
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(os.environ.get("AI_MUSIC_ANIMATOR_PORT", "8001")),
        log_level="error",
        access_log=False,
    )
