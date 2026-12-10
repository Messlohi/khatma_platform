# Progress Report

## Completed Features

### Core Infrastructure

- [x] Multi-tenant Khatma system with unique Khatma IDs
- [x] SQLite database with WAL mode for concurrency
- [x] Database migrations for schema updates
- [x] Arabic text normalization for user names

### Telegram Bot

- [x] `/start` - Welcome message with instructions
- [x] `/join` - Reserve hizb (with inline keyboard)
- - `/return` - Return hizb
- [x] `/hizb` - View user's assigned hizbs
- [x] `/done` - Mark hizb as completed
- [x] `/status` - View Khatma progress
- [x] `/reset` - Reset Khatma (admin only)
- [x] `/deadline` - Set Khatma deadline
- [x] Keyword-based handlers for natural language

### Web Interface

- [x] Khatma viewing page with hizb grid
- [x] User login/registration system
- [x] PIN-based authentication
- [x] Real-time hizb status updates
- [x] Progress statistics display
- [x] Share link functionality

### Admin/Developer Dashboard

- [x] Global statistics view
- [x] List all Khatmas with pagination
- [x] Filter by progress and activity
- [x] Khatma detail view with user management
- [x] Remove users from Khatma
- [x] Reset Khatma progress

### Data Management

- [x] User hizb assignments tracking
- [x] Completion history
- [x] Activity feed
- [x] Intentions/dedications system

### New Features (Recent)

- [x] Flexible Khatma Types: Support "Sahm" (random), "Manual", "sequential", and "range" selection
- [x] Audit Log: Track who did what (reserved/returned/completed) in activity_log table
- [x] Activity Log API endpoints for admin review
- [x] Fixed activity feed timestamp mapping key (`time` to `timestamp` in frontend and backend) and resolved `NULL` timestamp issues in `mark_all_done` batch completions by explicitly setting `datetime('now')`. Updated all historical NULL values.
- [x] Auto-Assignment Modal: Automatically prompt connected web users without active assignments to reserve N Hizbs sequentially or randomly, with support for all translation locales.
- [x] Rotation Khatmas: configurable hizbs per person, bulk participant names with per-person quotas, coverage warnings, auto/admin round closing, and configurable round length (`rotation_interval_days`, default 1 day).
- [x] Round safety: duplicate-completion guard, undo last closed round from its snapshot, and a full rotation schedule preview with CSV/print export.
- [x] Schedule readability: matrix / by-round / by-reader views (by-round default for >12 readers), LTR-isolated hizb numbers, and view-aware print orientation.

## Known Issues (Historical)

- Race conditions in user registration (fixed with unique index)
- Duplicate user entries (mitigated with normalization)
- Timestamp migration for activity feed

## Deployment

- Configured for PythonAnywhere deployment
- Web-only startup; no Telegram proxy or token required
- Gunicorn ready for production

### Admin Reading Reminder Share

- Added a share option for all users that prepares a WhatsApp-ready reminder with completed, remaining, and reserved Hizb counts, encouragement, and the Khatma link.
- Localized the reminder option and message in Arabic, English, and French.
- Automated scheduled delivery remains unimplemented: the user wants the existing WhatsApp group only and does not have Meta Business Platform set up; no admin-push fallback was selected.
- Updated the shared reading reminder with encouraging wording and time remaining until the Khatma deadline, including imminent, overdue, unset, and invalid deadline states.
