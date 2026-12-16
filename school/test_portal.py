"""HTTP-level checks for role access and shared school records."""

import json
import tempfile
import threading
import unittest
from datetime import date, timedelta
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import server


class PortalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        environment = patch.dict("os.environ", {"DATABASE_URL": "", "POSTGRES_URL": "", "VERCEL": ""})
        environment.start()
        cls.addClassCleanup(environment.stop)
        cls.folder = tempfile.TemporaryDirectory(dir=server.ROOT)
        cls.original_db = server.DB
        server.DB = Path(cls.folder.name) / "test.sqlite3"
        server.initialize(True)
        cls.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.http.demo = True
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DB = cls.original_db
        cls.folder.cleanup()

    def request(self, method, path, data=None, cookie="", status=200):
        connection = HTTPConnection("127.0.0.1", self.http.server_port, timeout=5)
        headers = {"Cookie": cookie, "X-School-Request": "1", "Content-Type": "application/json"}
        try:
            connection.request(method, "/api/" + path, json.dumps(data) if data is not None else None, headers)
            response = connection.getresponse()
            result = json.loads(response.read())
            self.assertEqual(status, response.status, result)
            return result, (response.getheader("Set-Cookie") or "").split(";")[0]
        finally:
            connection.close()

    def sign_in(self, role, email=None, password=server.DEMO_PASSWORD):
        account, cookie = self.request("POST", "login", {
            "email": email or role + "@cedargrove.school", "password": password,
        })
        self.assertEqual(role, account["user"]["role"])
        return cookie

    def portal(self, cookie):
        return self.request("GET", "portal", cookie=cookie)[0]

    def test_school_workflows(self):
        self.request("GET", "portal", status=401)
        self.request("POST", "login", {"email": "admin@cedargrove.school", "password": "wrong"}, status=401)
        admin = self.sign_in("admin")
        teacher = self.sign_in("teacher")
        parent = self.sign_in("parent")
        snapshot = self.portal(admin)
        self.assertEqual(12, len(snapshot["students"]))
        self.assertEqual({"7-A"}, {student["class"] for student in self.portal(teacher)["students"]})
        family = self.portal(parent)
        self.assertEqual([1], [child["id"] for child in family["students"]])
        self.assertNotIn("notes", family["students"][0])
        self.assertNotIn("accounts", family)
        today = snapshot["today"]

        attendance = {"day": today, "entries": [{"student_id": 1, "status": "Late", "previous_status": None}]}
        self.request("POST", "attendance", attendance, parent, 403)
        invalid = {"day": today, "entries": attendance["entries"] + [{"student_id": 5, "status": "Present"}]}
        self.request("POST", "attendance", invalid, teacher, 404)
        self.assertFalse(any(row["day"] == today for row in self.portal(parent)["attendance"]))
        self.request("POST", "attendance", attendance, teacher)
        self.assertEqual("Late", self.portal(parent)["attendance"][0]["status"])

        yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
        original = next((row["status"] for row in family["attendance"] if row["day"] == yesterday), None)
        self.request("POST", "attendance", {"day": yesterday, "entries": [
            {"student_id": 1, "status": "Absent", "previous_status": original},
        ]}, teacher)
        self.request("POST", "attendance", {"day": today, "entries": [
            {"student_id": 2, "status": "Present", "previous_status": None},
            {"student_id": 1, "status": "Absent", "previous_status": None},
        ]}, teacher, 409)
        self.assertFalse(any(row["student_id"] == 2 and row["day"] == today
                             for row in self.portal(teacher)["attendance"]))
        duplicate = {"day": today, "entries": [{"student_id": 1, "status": "Excused"}] * 2}
        self.request("POST", "attendance", duplicate, teacher, 400)
        tomorrow = (date.fromisoformat(today) + timedelta(days=1)).isoformat()
        self.request("POST", "attendance", {**attendance, "day": tomorrow}, teacher, 400)
        correction = {"day": today, "entries": [{"student_id": 1, "status": "Present", "previous_status": "Late"}]}
        self.request("POST", "attendance", correction, teacher)
        attendance_snapshot = self.portal(parent)
        relevant = [row for row in attendance_snapshot["attendance"] if row["day"] in (today, yesterday)]
        self.assertEqual([(today, "Present"), (yesterday, "Absent")], [(row["day"], row["status"]) for row in relevant])
        self.assertTrue(any(item["title"] == "Attendance corrected" and today in item["details"]
                            for item in attendance_snapshot["notifications"]))

        mark = {
            "student_id": 1, "exam": "Practice quiz", "subject": "Science", "score": 17,
            "maximum": 20, "day": today, "remarks": "Good progress", "visibility": "Draft",
        }
        self.request("POST", "marks", mark, teacher)
        self.assertFalse(any(item["exam"] == mark["exam"] for item in self.portal(parent)["marks"]))
        saved = next(item for item in self.portal(teacher)["marks"] if item["exam"] == mark["exam"])
        self.request("PUT", f"marks/{saved['id']}", {**mark, "visibility": "Published"}, teacher)
        self.assertTrue(any(item["exam"] == mark["exam"] for item in self.portal(parent)["marks"]))

        notice = {"title": "Uniform update", "details": "Wear sports uniforms.", "tag": "Important", "audience": "parent"}
        self.request("POST", "notices", notice, admin)
        self.assertTrue(any(item["title"] == notice["title"] for item in self.portal(parent)["notices"]))
        self.assertFalse(any(item["title"] == notice["title"] for item in self.portal(teacher)["notices"]))
        calendar = {"title": "Founders Day", "type": "Holiday", "start": today, "end": today,
                    "location": "Campus", "details": "School closed for the full day."}
        self.request("POST", "events", calendar, teacher, 403)
        self.request("POST", "events", calendar, admin)
        self.request("POST", "attendance", {"day": today, "entries": [
            {"student_id": 2, "status": "Present", "previous_status": None},
        ]}, teacher, 400)
        event = next(item for item in self.portal(parent)["events"] if item["title"] == calendar["title"])
        self.request("PUT", f"events/{event['id']}", {**calendar, "details": "School and office closed."}, admin)
        self.assertTrue(any(item["details"] == "School and office closed." for item in self.portal(teacher)["events"]))
        self.request("POST", "notifications/read", {}, parent)
        self.assertTrue(all(item["read"] for item in self.portal(parent)["notifications"]))
        self.assertTrue(any(not item["read"] for item in self.portal(teacher)["notifications"]))
        self.request("DELETE", f"events/{event['id']}", cookie=admin)
        self.assertFalse(any(item["id"] == event["id"] for item in self.portal(parent)["events"]))

        student = {
            "name": "Sample Student", "admission": "CG-TEST", "class": "10-A", "roll": 11,
            "dob": "2010-01-01", "joined": today, "guardian": "Sample Guardian", "email": "guardian@example.com",
            "phone": "0000000000", "address": "Pune", "notes": "Private admin note",
        }
        self.request("POST", "students", student, admin)
        record = next(item for item in self.portal(admin)["students"] if item["admission"] == student["admission"])
        self.request("PUT", f"students/{record['id']}", {**student, "roll": 12}, admin)
        account = {"name": "Sample Guardian", "email": "guardian@example.com", "role": "parent",
                   "student_id": record["id"], "password": "TestPass!1234"}
        self.request("POST", "accounts", account, admin)
        guardian = self.sign_in("parent", account["email"], account["password"])
        self.assertEqual([12], [child["roll"] for child in self.portal(guardian)["students"]])
        self.request("POST", "password", {"current": account["password"], "password": "ChangedPass!1234"}, guardian)
        self.request("GET", "portal", cookie=guardian, status=401)
        guardian = self.sign_in("parent", account["email"], "ChangedPass!1234")
        self.request("POST", "logout", {}, guardian)
        self.request("GET", "portal", cookie=guardian, status=401)


if __name__ == "__main__":
    unittest.main()
