# Switch Logs Checker

Concurrent Cisco IOS switch log collector with a CLI script and a FastAPI service.

## Files

- `logg.py` — Concurrent log collector using Netmiko (`ThreadPoolExecutor`).
- `api.py` — FastAPI server exposing `/run`, `/latest`, `/latest/text`, and `/health`.
- `switches.json` — Production switch inventory (Data Center & MDF Cisco IOS switches).
- `switches.test.json` — Small 2-switch inventory for quick testing.
- `credentials.json` — Switch login credentials and API key (`api_key`).
- `latest_result.json` — Auto-generated cache of the most recent `/run` result.

## Requirements

- Python 3.13+ (tested on Python 3.14)
- Create a virtual environment and install dependencies:

Linux (`bash`):
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (`cmd`):
```cmd
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Configuration

### `credentials.json`

```json
{
  "username": "admin",
  "password": "your_switch_password",
  "api_key": "your_api_key"
}
```

Environment variables override `credentials.json` when set:
- `IDF_USERNAME`
- `IDF_PASSWORD`
- `API_KEY`

### `switches.json`

Each entry in `"switches"` supports:
- `ip` (required) — Switch IP address.
- `device_type` (required) — Netmiko device type (e.g. `cisco_ios_telnet`).
- `group` (optional) — Group label (e.g. `Data Center`, `MDF`).
- `fallback_name` (optional) — Name shown if the hostname cannot be read or connection fails.
- `command` (optional) — Defaults to `show logging`.
- `username` / `password` (optional) — Per-switch credential overrides.

## CLI Usage

Linux (`bash`):
```bash
python3 logg.py
python3 logg.py switches.test.json
```

Windows (`cmd`):
```cmd
python logg.py
python logg.py switches.test.json
```

## API Usage

Start the API server (Linux / Windows):
```bash
uvicorn api:app --host 0.0.0.0 --port 8000
```

Interactive docs are available at `http://localhost:8000/docs` (click **Authorize** and enter your `api_key` from `credentials.json`).

### Endpoints

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | Server status, whether a run is active, and whether a cached result exists. |
| `POST` | `/run` | `X-API-Key` | Triggers a log check (`?config=switches.test.json` optional) and saves the result. |
| `GET` | `/latest` | `X-API-Key` | Returns the latest run as JSON. |
| `GET` | `/latest/text` | `X-API-Key` | Returns the latest run as plain text. |

### `curl` Examples (`cmd`)

```cmd
curl http://localhost:8000/health
curl -X POST -H "X-API-Key: YOUR_API_KEY" http://localhost:8000/run
curl -X POST -H "X-API-Key: YOUR_API_KEY" "http://localhost:8000/run?config=switches.test.json"
curl -H "X-API-Key: YOUR_API_KEY" http://localhost:8000/latest
curl -H "X-API-Key: YOUR_API_KEY" http://localhost:8000/latest/text
```

## Running as a Service

### Linux (`systemd`)

Create `/etc/systemd/system/switch-logs.service` (update `User` and paths to match your deployment directory):

```ini
[Unit]
Description=Switch Logs API
After=network.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/opt/switch_logs
ExecStart=/opt/switch_logs/.venv/bin/uvicorn api:app --host 0.0.0.0 --port 8000
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable and start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now switch-logs
sudo systemctl status switch-logs
```

View logs:
```bash
journalctl -u switch-logs -f
```

### Windows (`NSSM` or Task Scheduler)

Using [NSSM](https://nssm.cc/) in an elevated `cmd` prompt:
```cmd
nssm install SwitchLogs "C:\path\to\switch_logs\.venv\Scripts\python.exe" "-m uvicorn api:app --host 0.0.0.0 --port 8000"
nssm set SwitchLogs AppDirectory "C:\path\to\switch_logs"
nssm start SwitchLogs
```

Or using Windows Task Scheduler (`schtasks`) to start at boot:
```cmd
schtasks /Create /TN "SwitchLogsAPI" /SC ONSTART /RU SYSTEM /TR "cmd /c cd /d C:\path\to\switch_logs && .venv\Scripts\python.exe -m uvicorn api:app --host 0.0.0.0 --port 8000"
```
