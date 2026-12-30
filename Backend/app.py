"""Public Campus Connect API backed by Supabase."""

import os
from uuid import UUID, uuid4

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from postgrest import APIError
from supabase import Client, create_client

load_dotenv()

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
supabase: Client | None = (
    create_client(supabase_url, supabase_key) if supabase_url and supabase_key else None
)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Max-Age"] = "86400"
    return response


@app.route("/api/<path:_path>", methods=["OPTIONS"])
def cors_preflight(_path):
    return ("", 204)


@app.errorhandler(APIError)
def handle_database_error(error):
    code = getattr(error, "code", None)
    message = getattr(error, "message", "Database request failed")
    lowered_message = (message or "").lower()
    if (code == "PGRST202" or "could not find the function public.register_for_event" in lowered_message):
        return jsonify({
            "error": "Supabase registration setup is missing. Run Backend/migrations/001_atomic_event_operations.sql in the SQL Editor for the project configured by SUPABASE_URL, then refresh this page."
        }), 503
    if (code == "PGRST205" or "could not find the table 'public.registrations'" in lowered_message):
        return jsonify({
            "error": "Supabase cannot expose public.registrations. Confirm the table exists, then run Backend/migrations/001_atomic_event_operations.sql in the SQL Editor."
        }), 503
    if code == "23505":
        return jsonify({"error": "Registration already exists"}), 409
    if code == "P0001":
        if message == "event_full":
            return jsonify({"error": "Event is full"}), 409
        if message == "event_closed":
            return jsonify({"error": "Event is not open for registration"}), 409
        if message == "already_registered":
            return jsonify({"error": "User is already registered for this event"}), 409
        if message == "capacity_below_registrations":
            return jsonify({
                "error": "Capacity cannot be lower than the current registration count"
            }), 409
    if code == "P0002":
        return jsonify({"error": "Event not found"}), 404
    return jsonify({"error": message}), 500


def db():
    if supabase is None:
        return None, (jsonify({"error": "Supabase is not configured"}), 503)
    return supabase, None


def valid_uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def json_object():
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else None


def database_role(role):
    role = str(role or "").strip().lower()
    return "attendee" if role == "student" else role


@app.get("/")
def index():
    return jsonify({"service": "Campus Connect API", "status": "ok"})


@app.get("/api/users")
def list_users():
    client, error = db()
    if error:
        return error
    query = client.table("users").select("id, email, role").order("email")
    role = request.args.get("role")
    if role:
        query = query.eq("role", database_role(role))
    return jsonify(query.execute().data)


@app.post("/api/users")
def create_user():
    payload = json_object()
    if not payload:
        return jsonify({"error": "Request body must be a JSON object"}), 400
    email = str(payload.get("email", "")).strip().lower()
    role = str(payload.get("role", "")).strip().lower()
    if not email or "@" not in email:
        return jsonify({"error": "A valid email is required"}), 400
    if role not in ("student", "attendee", "organizer"):
        return jsonify({"error": "role must be student or organizer"}), 400
    role = database_role(role)
    client, error = db()
    if error:
        return error
    existing = client.table("users").select("id").eq("email", email).limit(1).execute()
    if existing.data:
        return jsonify({"error": "A profile with this email already exists"}), 409
    result = client.table("users").insert({
        "id": str(uuid4()), "email": email, "role": role,
    }).execute()
    return jsonify(result.data[0]), 201


@app.get("/api/events")
def list_events():
    client, error = db()
    if error:
        return error
    columns = "id, organizer_id, title, capacity, status, registrations(count)"
    query = client.table("events").select(columns)
    status = request.args.get("status")
    organizer_id = request.args.get("organizer_id")
    if status:
        query = query.eq("status", status)
    if organizer_id:
        organizer_id = valid_uuid(organizer_id)
        if not organizer_id:
            return jsonify({"error": "organizer_id must be a valid UUID"}), 400
        query = query.eq("organizer_id", organizer_id)
    try:
        rows = query.order("title").execute().data
    except APIError as error:
        # Keep event browsing available if registrations has not yet been exposed
        # to PostgREST. Counts become available after the migration is applied.
        if getattr(error, "code", None) not in ("PGRST200", "PGRST205"):
            raise
        query = client.table("events").select("id, organizer_id, title, capacity, status")
        if status:
            query = query.eq("status", status)
        if organizer_id:
            query = query.eq("organizer_id", organizer_id)
        rows = query.order("title").execute().data
        return jsonify([{**event, "registration_count": None} for event in rows])
    events = []
    for event in rows:
        count_rows = event.pop("registrations", None)
        count = count_rows[0].get("count", 0) if count_rows else None
        events.append({**event, "registration_count": count})
    return jsonify(events)


@app.get("/api/events/<event_id>")
def get_event(event_id):
    event_id = valid_uuid(event_id)
    if not event_id:
        return jsonify({"error": "event id must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("events").select("id, organizer_id, title, capacity, status")
              .eq("id", event_id).maybe_single().execute())
    if not result.data:
        return jsonify({"error": "Event not found"}), 404
    return jsonify(result.data)


@app.post("/api/events")
def create_event():
    payload = json_object()
    if not payload:
        return jsonify({"error": "Request body must be a JSON object"}), 400
    organizer_id = valid_uuid(payload.get("organizer_id"))
    title = str(payload.get("title", "")).strip()
    capacity = payload.get("capacity")
    if not organizer_id:
        return jsonify({"error": "organizer_id must be a valid UUID"}), 400
    if not title:
        return jsonify({"error": "Event title is required"}), 400
    try:
        capacity = int(capacity)
        if capacity < 1:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "capacity must be a positive integer"}), 400
    status = str(payload.get("status", "open")).strip().lower()
    if status not in ("open", "closed"):
        return jsonify({"error": "status must be open or closed"}), 400
    client, error = db()
    if error:
        return error
    result = client.table("events").insert({
        "organizer_id": organizer_id, "title": title,
        "capacity": capacity, "status": status,
    }).execute()
    return jsonify(result.data[0]), 201


@app.patch("/api/events/<event_id>")
def update_event(event_id):
    event_id = valid_uuid(event_id)
    if not event_id:
        return jsonify({"error": "event id must be a valid UUID"}), 400
    payload = json_object()
    if not payload:
        return jsonify({"error": "Request body must be a JSON object"}), 400
    updates = {}
    if "title" in payload:
        title = str(payload["title"]).strip()
        if not title:
            return jsonify({"error": "Event title cannot be empty"}), 400
        updates["title"] = title
    if "capacity" in payload:
        try:
            capacity = int(payload["capacity"])
            if capacity < 1:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "capacity must be a positive integer"}), 400
        updates["capacity"] = capacity
    if "status" in payload:
        status = str(payload["status"]).strip().lower()
        if status not in ("open", "closed"):
            return jsonify({"error": "status must be open or closed"}), 400
        updates["status"] = status
    if not updates:
        return jsonify({"error": "Provide title, capacity, or status to update"}), 400
    client, error = db()
    if error:
        return error
    result = client.rpc("update_event_details", {
        "p_event_id": event_id,
        "p_title": updates.get("title"),
        "p_capacity": updates.get("capacity"),
        "p_status": updates.get("status"),
    }).execute()
    updated = result.data
    if isinstance(updated, list):
        updated = updated[0] if updated else None
    if not updated:
        return jsonify({"error": "Event not found"}), 404
    return jsonify(updated)


@app.delete("/api/events/<event_id>")
def delete_event(event_id):
    event_id = valid_uuid(event_id)
    if not event_id:
        return jsonify({"error": "event id must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = client.rpc("delete_event_with_registrations", {
        "p_event_id": event_id,
    }).execute()
    deleted = result.data
    if isinstance(deleted, list):
        deleted = deleted[0] if deleted else False
    if not deleted:
        return jsonify({"error": "Event not found"}), 404
    return jsonify({"deleted": True, "id": event_id})


@app.post("/api/registrations")
def create_registration():
    payload = json_object()
    if not payload:
        return jsonify({"error": "Request body must be a JSON object"}), 400
    user_id = valid_uuid(payload.get("user_id"))
    event_id = valid_uuid(payload.get("event_id"))
    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id must be valid UUIDs"}), 400
    client, error = db()
    if error:
        return error
    # This database function serializes reservations on the event row so capacity
    # checks and inserts happen in one transaction across all API workers.
    result = client.rpc("register_for_event", {
        "p_user_id": user_id, "p_event_id": event_id,
    }).execute()
    data = result.data
    if isinstance(data, list):
        data = data[0] if data else None
    if not data:
        return jsonify({"error": "Registration could not be created"}), 500
    return jsonify(data), 201


@app.delete("/api/registrations")
def delete_registration():
    payload = json_object()
    if not payload:
        return jsonify({"error": "Request body must be a JSON object"}), 400
    user_id = valid_uuid(payload.get("user_id"))
    event_id = valid_uuid(payload.get("event_id"))
    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id must be valid UUIDs"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("registrations").delete().eq("user_id", user_id)
              .eq("event_id", event_id).execute())
    if not result.data:
        return jsonify({"error": "Registration not found"}), 404
    return jsonify({"deleted": True, "registration": result.data[0]})


@app.get("/api/me/registrations")
def current_user_registrations():
    user_id = valid_uuid(request.args.get("user_id"))
    if not user_id:
        return jsonify({"error": "user_id query parameter must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("registrations")
              .select("id, user_id, event_id, created_at, events(id, organizer_id, title, capacity, status)")
              .eq("user_id", user_id).order("created_at", desc=True).execute())
    return jsonify(result.data)


@app.get("/api/events/<event_id>/registrations")
def event_registrations(event_id):
    event_id = valid_uuid(event_id)
    if not event_id:
        return jsonify({"error": "event id must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("registrations")
              .select("id, user_id, event_id, created_at, users(id, email, role)")
              .eq("event_id", event_id).order("created_at", desc=True).execute())
    return jsonify(result.data)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
