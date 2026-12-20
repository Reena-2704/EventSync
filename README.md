# EventSync – Live Workshop Check-In

A Flask application for event registration, workshop sessions, role-based check-in and live attendance monitoring. The assigned project title is retained exactly as required by the Cybernaut SRS.

## Features

- Participant, volunteer checker and organizer roles
- Secure password hashing, CSRF-protected forms and server-side authorization
- Event and session creation
- Session capacity enforcement and waitlist status
- Unique participant check-in codes, downloadable QR images and expired-session code rejection
- Duplicate check-in prevention
- Live session counts via polling every 5 seconds
- Attendance CSV export
- Audit history for important actions
- SQLite persistence, demo data and automated tests
- Responsive dashboard UI

## Requirements

- Windows 10/11
- Python 3.10 or newer
- VS Code (recommended)

## Windows setup

Open PowerShell in the extracted `EventSync` folder:

```powershell
py -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

The app creates its SQLite database automatically in `instance/eventsync.db` and inserts demo accounts on the first run.

## Demo accounts

| Role | Email | Password |
|---|---|---|
| Organizer | organizer@eventsync.test | Organizer123! |
| Checker | checker@eventsync.test | Checker123! |
| Participant | participant@eventsync.test | Participant123! |

Change these demo passwords and set a strong `SECRET_KEY` before any public deployment. Demo accounts are for local evaluation only.

## Typical demonstration

1. Sign in as organizer and create an event.
2. Open the event and add a session with capacity.
3. Sign in as participant and register for that session.
4. Open participant dashboard and show the unique code and QR image.
5. Sign in as checker in another browser/private window.
6. Enter the code to check in the participant.
7. Submit the same code again to demonstrate duplicate rejection.
8. Observe the checker dashboard update within about 5 seconds.
9. Sign in as organizer and export the CSV / inspect the audit log.

## Run tests

```powershell
pytest -q
```

## Important implementation notes

- The live view uses HTTP polling every 5 seconds. It is intentionally simple and works without a WebSocket server. QR images encode the participant code; the checker enters that code in the check-in form (camera-based QR scanning is not included in this version).
- Check-in acceptance is enforced on the server and the database has a unique constraint on each registration's check-in record.
- Registration has a unique constraint on `(session_id, participant_id)`.
- Waitlisted registrations do not receive confirmed check-in eligibility.
- This starter project uses SQLite for local evaluation. For a multi-instance production deployment, use PostgreSQL and configure `DATABASE_URL`.
- For production, add rate limiting, HTTPS, secure cookie settings and a proper migration workflow before exposing the app publicly. CSRF protection is enabled for forms in this project. Do not use the development server for production.

## Project structure

- `app.py` – application factory, routes, authorization and seed data
- `models.py` – database models and constraints
- `config.py` – environment-based configuration
- `templates/` – role-specific pages
- `static/` – CSS and JavaScript
- `tests/` – automated acceptance tests

## SRS acceptance evidence checklist

- Two browser sessions: organizer/checker and participant
- Three timestamped check-in attempts: accepted, duplicate rejected, invalid code rejected
- Live count change visible within 5 seconds
- CSV attendance export
- Audit log showing accepted and rejected actions
- Automated tests passing
- Screenshot of role-based access denial (participant attempting organizer audit page)
