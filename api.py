import asyncio
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Security
from fastapi.responses import PlainTextResponse
from fastapi.security import APIKeyHeader

from logg import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_CREDENTIALS_PATH,
    collect_switch_logs,
    format_logs_text,
)

LATEST_RESULT_PATH = Path(__file__).with_name("latest_result.json")
BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Switch Logs API", version="1.0.0")

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_run_lock = asyncio.Lock()
_latest_result: dict[str, Any] | None = None


def _load_api_key() -> str:
    """Load the API key from API_KEY env var or credentials.json."""
    env_key = os.getenv("API_KEY")
    if env_key:
        return env_key
    if DEFAULT_CREDENTIALS_PATH.exists():
        with DEFAULT_CREDENTIALS_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("api_key"):
            return data["api_key"]
    raise RuntimeError(f"No api_key configured in {DEFAULT_CREDENTIALS_PATH} or API_KEY")


def require_api_key(api_key: str | None = Security(_api_key_header)) -> None:
    """Validate the X-API-Key header using constant-time comparison."""
    expected = _load_api_key()
    if not api_key or not hmac.compare_digest(api_key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


def _resolve_config_path(config: str | None) -> Path:
    """Resolve a config filename within the project directory."""
    if not config:
        return DEFAULT_CONFIG_PATH
    candidate = (BASE_DIR / config).resolve()
    if candidate.parent != BASE_DIR or not candidate.exists():
        raise HTTPException(status_code=400, detail=f"Invalid config file: {config}")
    return candidate


def _load_cached_result() -> dict[str, Any] | None:
    """Load the last persisted run from disk if present."""
    if _latest_result is not None:
        return _latest_result
    if LATEST_RESULT_PATH.exists():
        with LATEST_RESULT_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    return None


def _save_result(payload: dict[str, Any]) -> None:
    """Persist the latest run in memory and on disk."""
    global _latest_result
    _latest_result = payload
    with LATEST_RESULT_PATH.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)


@app.get("/health")
def health() -> dict[str, Any]:
    """Basic health and run-state check (public)."""
    return {
        "status": "ok",
        "running": _run_lock.locked(),
        "has_latest": _load_cached_result() is not None,
    }


@app.post("/run", dependencies=[Depends(require_api_key)])
async def run_log_check(
    config: str | None = Query(
        default=None,
        description="Optional config filename in this folder (e.g. switches.test.json)",
    ),
) -> dict[str, Any]:
    """Run switch log collection now and store it as the latest result."""
    if _run_lock.locked():
        raise HTTPException(status_code=409, detail="A switch log check is already running.")

    config_path = _resolve_config_path(config)

    async with _run_lock:
        started_at = datetime.now(timezone.utc).isoformat()
        t0 = time.monotonic()
        results = await asyncio.to_thread(
            collect_switch_logs,
            config_path,
            DEFAULT_CREDENTIALS_PATH,
        )
        duration = round(time.monotonic() - t0, 2)

    ok_count = sum(1 for item in results if item["ok"])
    payload = {
        "ran_at": started_at,
        "duration_seconds": duration,
        "config": config_path.name,
        "total": len(results),
        "succeeded": ok_count,
        "failed": len(results) - ok_count,
        "switches": results,
        "text": format_logs_text(results),
    }
    _save_result(payload)
    return payload


@app.get("/latest", dependencies=[Depends(require_api_key)])
def get_latest() -> dict[str, Any]:
    """Return the most recent switch log collection result as JSON."""
    result = _load_cached_result()
    if result is None:
        raise HTTPException(status_code=404, detail="No switch log check has been run yet.")
    return result


@app.get("/latest/text", response_class=PlainTextResponse, dependencies=[Depends(require_api_key)])
def get_latest_text() -> str:
    """Return the most recent switch log collection result as plain text."""
    result = _load_cached_result()
    if result is None:
        raise HTTPException(status_code=404, detail="No switch log check has been run yet.")
    return result["text"]
