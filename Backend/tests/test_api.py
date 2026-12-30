import threading
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor

from postgrest import APIError

import app as api_module


class Query:
    def __init__(self, database, table):
        self.database = database
        self.table_name = table
        self.action = "select"
        self.filters = []
        self.payload = None
        self.count_exact = False
        self.sort = None
        self.columns = "*"

    def select(self, columns="*", count=None):
        self.count_exact = count == "exact"
        self.columns = columns
        self.database.last_select = columns
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, column, desc=False):
        self.sort = (column, desc)
        return self

    def limit(self, _value):
        return self

    def maybe_single(self):
        return self

    def insert(self, payload):
        self.action, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.action, self.payload = "update", payload
        return self

    def delete(self):
        self.action = "delete"
        return self

    def execute(self):
        with self.database.lock:
            rows = self.database.tables[self.table_name]
            matches = [row for row in rows if all(row.get(key) == value for key, value in self.filters)]
            if self.action == "select":
                if self.sort:
                    key, desc = self.sort
                    matches.sort(key=lambda row: row.get(key) or "", reverse=desc)
                result = [dict(row) for row in matches]
                if self.table_name == "events" and "registrations(count)" in self.columns:
                    for row in result:
                        row["registrations"] = [{
                            "count": len([reg for reg in self.database.tables["registrations"]
                                          if reg["event_id"] == row["id"]]),
                        }]
                if self.table_name == "registrations":
                    for row in result:
                        event = next((item for item in self.database.tables["events"] if item["id"] == row["event_id"]), None)
                        user = next((item for item in self.database.tables["users"] if item["id"] == row["user_id"]), None)
                        if "events(" in self.database.last_select:
                            row["events"] = dict(event) if event else None
                        if "users(" in self.database.last_select:
                            row["users"] = dict(user) if user else None
                return SimpleNamespace(data=result, count=len(result) if self.count_exact else None)
            if self.action == "insert":
                row = dict(self.payload)
                row.setdefault("id", str(uuid4()))
                row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                rows.append(row)
                return SimpleNamespace(data=[dict(row)], count=None)
            if self.action == "update":
                for row in matches:
                    row.update(self.payload)
                return SimpleNamespace(data=[dict(row) for row in matches], count=None)
            for row in matches:
                rows.remove(row)
            return SimpleNamespace(data=[dict(row) for row in matches], count=None)


class FakeSupabase:
    def __init__(self):
        self.lock = threading.RLock()
        self.last_select = ""
        self.tables = {"users": [], "events": [], "registrations": []}

    def table(self, table):
        return Query(self, table)

    def rpc(self, name, params):
        return RpcQuery(self, name, params)


class RpcQuery:
    def __init__(self, database, name, params):
        self.database, self.name, self.params = database, name, params

    def execute(self):
        with self.database.lock:
            events = self.database.tables["events"]
            registrations = self.database.tables["registrations"]
            event_id = self.params.get("p_event_id")
            event = next((row for row in events if row["id"] == event_id), None)
            if self.name == "register_for_event":
                user_id = self.params["p_user_id"]
                if not event:
                    raise APIError({"code": "P0002", "message": "event_not_found"})
                if (event.get("status") or "open").lower() in ("closed", "cancelled", "canceled", "archived"):
                    raise APIError({"code": "P0001", "message": "event_closed"})
                if any(row["user_id"] == user_id and row["event_id"] == event_id for row in registrations):
                    raise APIError({"code": "P0001", "message": "already_registered"})
                if len([row for row in registrations if row["event_id"] == event_id]) >= event["capacity"]:
                    raise APIError({"code": "P0001", "message": "event_full"})
                created = {"id": str(uuid4()), "user_id": user_id, "event_id": event_id,
                           "created_at": datetime.now(timezone.utc).isoformat()}
                registrations.append(created)
                return SimpleNamespace(data=created)
            if self.name == "update_event_details":
                if not event:
                    raise APIError({"code": "P0002", "message": "event_not_found"})
                count = len([row for row in registrations if row["event_id"] == event_id])
                capacity = self.params.get("p_capacity")
                if capacity is not None and capacity < count:
                    raise APIError({"code": "P0001", "message": "capacity_below_registrations"})
                for key, column in (("p_title", "title"), ("p_capacity", "capacity"), ("p_status", "status")):
                    if self.params.get(key) is not None:
                        event[column] = self.params[key]
                return SimpleNamespace(data=dict(event))
            if not event:
                return SimpleNamespace(data=False)
            self.database.tables["registrations"] = [row for row in registrations if row["event_id"] != event_id]
            events.remove(event)
            return SimpleNamespace(data=True)


class ApiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.original_client = api_module.supabase
        self.database = FakeSupabase()
        api_module.supabase = self.database
        api_module.app.config.update(TESTING=True)
        self.client = api_module.app.test_client()
        self.student_id = self.create_user("student@campus.edu", "student")
        self.organizer_id = self.create_user("organizer@campus.edu", "organizer")
        self.second_student_id = self.create_user("second@campus.edu", "student")
        event = self.client.post("/api/events", json={
            "organizer_id": self.organizer_id, "title": "Campus Workshop",
            "capacity": 1, "status": "open",
        })
        self.event_id = event.get_json()["id"]

    def tearDown(self):
        api_module.supabase = self.original_client

    def create_user(self, email, role):
        response = self.client.post("/api/users", json={"email": email, "role": role})
        self.assertEqual(response.status_code, 201)
        return response.get_json()["id"]

    def test_missing_supabase_registration_setup_has_actionable_error(self):
        with api_module.app.test_request_context():
            response, status = api_module.handle_database_error(APIError({
                "code": "PGRST202",
                "message": "Could not find the function public.register_for_event(p_event_id, p_user_id) in the schema cache",
            }))
        self.assertEqual(status, 503)
        self.assertIn("001_atomic_event_operations.sql", response.get_json()["error"])

    def test_student_registration_and_organizer_management_flow(self):
        students = self.client.get("/api/users?role=student")
        self.assertEqual(students.status_code, 200)
        self.assertEqual(len(students.get_json()), 2)
        self.assertTrue(all(user["role"] == "attendee" for user in students.get_json()))
        self.assertEqual(self.client.get("/api/events").get_json()[0]["title"], "Campus Workshop")
        self.assertEqual(self.client.get(f"/api/events/{self.event_id}").status_code, 200)

        registered = self.client.post("/api/registrations", json={
            "user_id": self.student_id, "event_id": self.event_id,
        })
        self.assertEqual(registered.status_code, 201)
        refreshed_event = self.client.get("/api/events").get_json()[0]
        self.assertEqual(refreshed_event["registration_count"], 1)
        self.assertEqual(self.client.get(f"/api/me/registrations?user_id={self.student_id}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/events/{self.event_id}/registrations").get_json()[0]["users"]["email"], "student@campus.edu")

        duplicate = self.client.post("/api/registrations", json={
            "user_id": self.student_id, "event_id": self.event_id,
        })
        full = self.client.post("/api/registrations", json={
            "user_id": self.second_student_id, "event_id": self.event_id,
        })
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(full.status_code, 409)

        too_small = self.client.patch(f"/api/events/{self.event_id}", json={"capacity": 0})
        self.assertEqual(too_small.status_code, 400)
        self.assertEqual(self.client.patch(f"/api/events/{self.event_id}", json={"capacity": 2}).status_code, 200)
        second_registration = self.client.post("/api/registrations", json={
            "user_id": self.second_student_id, "event_id": self.event_id,
        })
        self.assertEqual(second_registration.status_code, 201)
        below_count = self.client.patch(f"/api/events/{self.event_id}", json={"capacity": 1})
        self.assertEqual(below_count.status_code, 409)
        self.assertEqual(self.client.patch(f"/api/events/{self.event_id}", json={"status": "closed"}).status_code, 200)
        third_student_id = self.create_user("third@campus.edu", "student")
        closed = self.client.post("/api/registrations", json={
            "user_id": third_student_id, "event_id": self.event_id,
        })
        self.assertEqual(closed.status_code, 409)

        removed = self.client.delete("/api/registrations", json={
            "user_id": self.student_id, "event_id": self.event_id,
        })
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.delete(f"/api/events/{self.event_id}").status_code, 200)
        self.assertEqual(self.client.get("/api/events").get_json(), [])

    def test_simultaneous_registrations_never_exceed_capacity(self):
        self.database.tables["events"][0]["capacity"] = 3
        student_ids = [self.student_id, self.organizer_id, self.second_student_id]
        student_ids.extend(self.create_user(f"extra{index}@campus.edu", "student") for index in range(9))

        def register(user_id):
            with api_module.app.test_client() as client:
                return client.post("/api/registrations", json={
                    "user_id": user_id, "event_id": self.event_id,
                }).status_code

        with ThreadPoolExecutor(max_workers=12) as executor:
            statuses = list(executor.map(register, student_ids))
        self.assertEqual(statuses.count(201), 3)
        self.assertEqual(statuses.count(409), len(student_ids) - 3)
        self.assertEqual(len(self.database.tables["registrations"]), 3)


if __name__ == "__main__":
    unittest.main()
