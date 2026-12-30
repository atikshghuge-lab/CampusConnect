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

### React frontend

In a second terminal from the repository root:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

The Vite app uses `VITE_API_URL` to reach Flask. It polls the API every 10 seconds and refreshes when the browser tab becomes active.

## API routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/events` | List events; optionally filter with `?status=` |
| GET | `/api/events/<id>` | Get an event |
| POST | `/api/registrations` | Register with JSON `{"user_id":"<uuid>","event_id":"<uuid>"}` |
| GET | `/api/me/registrations?user_id=<uuid>` | List registrations for a user |
| GET | `/api/events/<id>/registrations` | List event registrations and user details |
| GET | `/api/users` | List available switchable profiles |
| POST | `/api/users` | Create a profile with `email` and `role` (`student` or `organizer`) |
| POST | `/api/events` | Create an event with `organizer_id`, `title`, `capacity`, and `status` |
| PATCH | `/api/events/<id>` | Edit title, capacity, or status |
| DELETE | `/api/events/<id>` | Delete the event and its registrations |
| DELETE | `/api/registrations` | Deregister with JSON `user_id` and `event_id` |

## Deploy to Render

The root `render.yaml` defines the Flask API and React static site. Connect this repository to Render using the Blueprint flow. Set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` for the API, then set `VITE_API_URL` on the static site to the deployed API URL. Render installs `Backend/requirements.txt` and serves the frontend build from `frontend/dist`.

## Deploy the frontend to Vercel

Import this repository in Vercel and set the project root directory to `frontend`. The project uses `npm install`, `npm run build`, and `dist`; `frontend/vercel.json` includes these settings and an SPA rewrite to `index.html`. Add `VITE_API_URL=https://<your-render-api>.onrender.com` for Production, Preview, and Development as needed. The production frontend rejects non-HTTPS API URLs. API requests use the Flask routes documented above, send JSON for writes, and accept JSON responses.

Before using registration, capacity edits, or event deletion, run `Backend/migrations/001_atomic_event_operations.sql` in the Supabase SQL Editor. Its functions serialize seat reservations per event and make capacity changes and event deletion transactional. These functions are intentionally granted to the anonymous and authenticated Data API roles and run with their owner's database privileges, so the app's no-login model also permits public registration, event edits, and event deletion. Keep this only for a project where those operations are meant to be public.

## Database access

This API intentionally has no user authentication. The Supabase publishable key still follows the project's database Row Level Security policies, so configure policies that permit the operations this API needs. Do not put a Supabase secret or service-role key in this public deployment.
