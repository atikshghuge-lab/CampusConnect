# Campus Connect API

Flask API for browsing events and managing event registrations with Supabase.

## Local setup

Use Python 3.10 or newer. From the repository root:

```powershell
cd Backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in `Backend/.env`, then start the app:

```powershell
python app.py
```

The local API is available at `http://127.0.0.1:5000`.

## API routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/events` | List events; optionally filter with `?status=` |
| GET | `/api/events/<id>` | Get an event |
| POST | `/api/registrations` | Register with JSON `{"user_id":"<uuid>","event_id":"<uuid>"}` |
| GET | `/api/me/registrations?user_id=<uuid>` | List registrations for a user |
| GET | `/api/events/<id>/registrations` | List event registrations and user details |

## Deploy to Render

The root `render.yaml` defines a Python web service with `Backend` as its root directory. Connect this repository to Render using the Blueprint flow, then provide `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` as service environment variables. Render installs `Backend/requirements.txt` and starts the app with Gunicorn.

## Database access

This API intentionally has no user authentication. The Supabase publishable key still follows the project's database Row Level Security policies, so configure policies that permit the operations this API needs. Do not put a Supabase secret or service-role key in this public deployment.
