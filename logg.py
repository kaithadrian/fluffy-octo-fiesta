#!/usr/bin/env python3
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
from typing import Any

from netmiko import ConnectHandler

DEFAULT_CONFIG_PATH = Path(__file__).with_name("switches.json")
DEFAULT_CREDENTIALS_PATH = Path(__file__).with_name("credentials.json")
DEFAULT_TIMEOUT = 10
LOG_TAIL_LINES = 10


def load_switches(config_path: str | Path = DEFAULT_CONFIG_PATH) -> list[dict[str, Any]]:
    """Load switch definitions from a JSON config file."""
    with Path(config_path).open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    switches = data.get("switches", [])
    if not switches:
        raise ValueError(f"No switches found in {config_path}")
    return switches


def load_credentials(
    credentials_path: str | Path = DEFAULT_CREDENTIALS_PATH,
) -> tuple[str, str]:
    """Load switch credentials from a JSON file (env vars override if set)."""
    data: dict[str, Any] = {}
    path = Path(credentials_path)
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)

    username = os.getenv("IDF_USERNAME") or data.get("username", "admin")
    password = os.getenv("IDF_PASSWORD") or data.get("password", "")
    if not password:
        raise ValueError(f"No password configured in {path} or IDF_PASSWORD")
    return username, password


def _fetch_switch_logs(
    item: tuple[int, dict[str, Any]],
    default_username: str,
    default_password: str,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Fetch the latest log lines from a single switch using Netmiko."""
    index, switch = item
    ip = switch["ip"]
    device_type = switch["device_type"]
    group = switch.get("group")
    command = switch.get("command", "show logging")
    username = switch.get("username", default_username)
    password = switch.get("password", default_password)

    device_params: dict[str, Any] = {
        "device_type": device_type,
        "host": ip,
        "username": username,
        "password": password,
        "secret": password,
        "timeout": timeout,
        "conn_timeout": timeout,
    }

    try:
        with ConnectHandler(**device_params) as conn:
            if device_type.startswith("cisco_ios") and password:
                conn.enable()
            device = conn.base_prompt or switch.get("fallback_name") or ip
            output = conn.send_command(command, read_timeout=timeout)

        lines = [line.rstrip() for line in output.splitlines() if line.strip()]
        return {
            "ip": ip,
            "device": device,
            "group": group,
            "ok": True,
            "logs": lines[-LOG_TAIL_LINES:],
            "error": None,
        }
    except Exception as exc:
        fallback = switch.get("fallback_name") or f"IDF12.{index}"
        return {
            "ip": ip,
            "device": fallback,
            "group": group,
            "ok": False,
            "logs": [f"ERROR: {exc}"],
            "error": str(exc),
        }


def collect_switch_logs(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    credentials_path: str | Path = DEFAULT_CREDENTIALS_PATH,
    max_workers: int | None = None,
) -> list[dict[str, Any]]:
    """Collect structured log results from all configured switches concurrently."""
    switches = load_switches(config_path)
    default_username, default_password = load_credentials(credentials_path)

    worker_count = max_workers or len(switches)
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        return list(
            executor.map(
                lambda item: _fetch_switch_logs(item, default_username, default_password),
                enumerate(switches, start=1),
            )
        )


def format_logs_text(results: list[dict[str, Any]]) -> str:
    """Format structured switch log results into the plain-text report."""
    sections = [
        f"{item['device']} - {item['ip']}\n" + "\n".join(item["logs"])
        for item in results
    ]
    return "\n\n".join(sections)


def idf_12_logs(
    config_path: str | Path = DEFAULT_CONFIG_PATH,
    credentials_path: str | Path = DEFAULT_CREDENTIALS_PATH,
    max_workers: int | None = None,
) -> str:
    """Collect the latest log lines from all configured switches concurrently."""
    results = collect_switch_logs(config_path, credentials_path, max_workers)
    return format_logs_text(results)


if __name__ == "__main__":
    config = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONFIG_PATH
    print(idf_12_logs(config))
