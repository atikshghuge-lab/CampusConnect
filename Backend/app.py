"""Public event and registration API backed by Supabase."""

import os
from uuid import UUID

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from postgrest import APIError
from supabase import Client, create_client


load_dotenv()

app = Flask(__name__)

supabase_url = os.environ.get("SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
supabase: Client | None = (
    create_client(supabase_url, supabase_key) if supabase_url and supabase_key else None
)


@app.after_request
def add_cors_headers(response):
    """Allow browser clients from any origin to call this public API."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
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
    if code == "23505":
        return jsonify({"error": "Registration already exists"}), 409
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


@app.get("/")
def index():
    return jsonify({"service": "Campus Connect API", "endpoints": [
        "GET /api/events",
        "GET /api/events/<id>",
        "POST /api/registrations",
        "GET /api/me/registrations?user_id=<uuid>",
        "GET /api/events/<id>/registrations",
    ]})


@app.get("/api/events")
def list_events():
    client, error = db()
    if error:
        return error
    query = client.table("events").select("id, organizer_id, title, capacity, status")
    status = request.args.get("status")
    if status:
        query = query.eq("status", status)
    result = query.execute()
    return jsonify(result.data)


@app.get("/api/events/<event_id>")
def get_event(event_id):
    event_id = valid_uuid(event_id)
    if not event_id:
        return jsonify({"error": "event id must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("events")
              .select("id, organizer_id, title, capacity, status")
              .eq("id", event_id).maybe_single().execute())
    if not result.data:
        return jsonify({"error": "Event not found"}), 404
    return jsonify(result.data)


@app.post("/api/registrations")
def create_registration():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be a JSON object"}), 400
    user_id = valid_uuid(payload.get("user_id"))
    event_id = valid_uuid(payload.get("event_id"))
    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id must be valid UUIDs"}), 400

    client, error = db()
    if error:
        return error

    event_result = (client.table("events").select("id, capacity, status")
                    .eq("id", event_id).maybe_single().execute())
    event = event_result.data
    if not event:
        return jsonify({"error": "Event not found"}), 404
    if event.get("status", "").lower() in ("closed", "cancelled", "canceled", "archived"):
        return jsonify({"error": "Event is not open for registration"}), 409

    existing = (client.table("registrations").select("id")
                .eq("user_id", user_id).eq("event_id", event_id).limit(1).execute())
    if existing.data:
        return jsonify({"error": "User is already registered for this event"}), 409

    capacity = event.get("capacity")
    if capacity is not None:
        count_result = (client.table("registrations").select("id", count="exact")
                        .eq("event_id", event_id).execute())
        if (count_result.count or 0) >= capacity:
            return jsonify({"error": "Event is full"}), 409

    created = (client.table("registrations")
               .insert({"user_id": user_id, "event_id": event_id})
               .execute())
    return jsonify(created.data[0]), 201


@app.get("/api/me/registrations")
def current_user_registrations():
    # With authentication intentionally disabled, the client identifies the user by UUID.
    user_id = valid_uuid(request.args.get("user_id"))
    if not user_id:
        return jsonify({"error": "user_id query parameter must be a valid UUID"}), 400
    client, error = db()
    if error:
        return error
    result = (client.table("registrations")
              .select("id, user_id, event_id, created_at, events(id, organizer_id, title, capacity, status)")
              .eq("user_id", user_id).execute())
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
              .eq("event_id", event_id).execute())
    return jsonify(result.data)


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
