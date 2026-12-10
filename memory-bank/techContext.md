# Tech Context

## Backend

- **Language**: Python 3
- **Framework**: Flask (web server)
- **Runtime**: Web-only; the unused Telegram integration has been removed
- **Database**: SQLite with WAL mode enabled

## Frontend

- **Templates**: Jinja2 (Flask)
- **Styling**: Custom CSS with responsive design
- **Language**: Arabic (RTL support)
- **JavaScript**: Vanilla JS for interactivity

## Key Dependencies

```
flask
gunicorn
```

## Database Schema

- `khatmas`: Multi-tenant Khatma instances
- `users`: User profiles (Telegram + Web)
- `hizb_assignments`: Active hizb reservations
- `completed_hizb`: Completed readings
- `settings`: Khatma configuration
- `intentions`: Niyyah/dedications
- `groups`: Legacy Telegram group support

## Configuration

- Environment variables for production (PythonAnywhere)
- Web startup requires no Telegram token, proxy configuration, or outbound network access
- Developer access key for admin dashboard

## PythonAnywhere Recovery

- Back up the live SQLite database using SQLite's backup facility before deploying;
  do not replace it with a database from this repository or copy only a live WAL database file.
- Deploy the updated `app.py` and `requirements.txt` to the existing application directory.
  Keep `KHATMA_DB` pointing to the existing production database and preserve other web settings.
- In the web app's configured virtualenv, run `python -m pip install -r requirements.txt`.
  The existing WSGI import remains `from app import app as application`.
- Reload the app from PythonAnywhere's Web tab. Check `/`, an existing khatma page,
  `/sw.js`, and `/api/check_update`, then inspect fresh error-log entries.
- `BOT_TOKEN` is no longer read and the old Telegram webhook is no longer served.
  Uninstalling the old Telegram package is optional and should only be done in a dedicated virtualenv.
- Revoke the retired bot token in BotFather: removing its former hard-coded default
  from the current source does not remove it from repository history.
- The previous all-page HTTP 500 was caused by Telegram initialization during WSGI import.
  The upstream proxy's HTTP 503 origin has not been established; the website no longer depends on it.

## Confirmed Failure and Fix References

- Before removal, `app.py:3698-3699` ran Telegram `initialize()` / `start()` during
  WSGI import. Injecting `NetworkError("httpx.ProxyError: 503 Service Unavailable")`
  into the real initialization path deterministically aborted import at line 3699.
  This explains the all-page HTTP 500; older SIGPIPEs and restart 502s are distinct.
- Current `app.py:2453-2454` creates the database manager and Flask app without
  Telegram initialization. Telegram handlers, token configuration, proxy setup,
  webhook, and `python-telegram-bot` requirement have been removed.
- `test_startup.py:46` covers import and page serving without Telegram/network;
  `test_startup.py:53` covers web khatma creation, login and booking;
  `test_startup.py:70` verifies old webhook POSTs are rejected, not acknowledged.
- Local inspection found python-telegram-bot 22.8 / httpx 0.28.1 and confirmed the
  request API accepts `proxy`, not `proxy_url`. Production versions and the cause
  of PythonAnywhere's proxy 503 were not established. No proxy workaround or
  dependency upgrade is needed after removing the unused integration.

## Focused Regression

Run `python -m unittest test_startup -q` with Flask installed. Tests use temporary
SQLite databases, forbid outbound connections and Telegram imports, and exercise
WSGI import, web routes, khatma creation, login, booking, and retired webhook rejection.
