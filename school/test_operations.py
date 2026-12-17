"""Exercise school workflows and role boundaries through the Flask API."""

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app import app
from school import server


class OperationsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for setting in (
            patch.dict("os.environ", {"DATABASE_URL": "", "POSTGRES_URL": "", "VERCEL": "", "SCHOOL_DEMO": "1"}),
            patch.object(server, "DB", Path(folder.name) / "demo.sqlite3"),
            patch.object(server, "school_day", return_value=date(2026, 7, 15)),
        ):
            setting.start()
            self.addCleanup(setting.stop)
        server.initialize(True)
        self.admin = self.login("admin@cedargrove.school", server.DEMO_PASSWORD)

    def call(self, client, method, route, data=None, status=200):
        response = client.open("/api/s/demo/" + route, method=method, json=data, headers={"X-School-Request": "1"})
        self.assertEqual(status, response.status_code, response.get_json())
        return response.get_json()

    def login(self, email, password):
        client = app.test_client()
        self.call(client, "POST", "login", {"email": email, "password": password})
        return client

    def add_account(self, role, **values):
        identity = f"{role}@example.com"
        password = "TestAccount!123"
        self.call(self.admin, "POST", "accounts", {
            "role": role, "email": identity, "name": role.title(), "password": password, **values,
        })
        return self.login(identity, password)

    def test_legacy_upgrade_and_school_year_results(self):
        family = self.login("parent@cedargrove.school", server.DEMO_PASSWORD)
        legacy = self.call(family, "GET", "portal")
        self.assertEqual([1], [row["id"] for row in legacy["students"]])
        self.assertEqual(5, len(legacy["marks"]))
        self.assertEqual("baseline", legacy["placements"][0]["source"])
        result = {"student_id": 1, "exam": "Term 1", "subject": "Science", "score": 40,
                  "maximum": 50, "visibility": "Published", "day": "2026-03-31"}
        self.call(self.admin, "POST", "marks", result)
        self.call(self.admin, "POST", "marks", {**result, "day": "2026-04-01"}, status=409)
        years = {x["academic_year"] for x in self.call(family, "GET", "portal")["marks"] if x["subject"] == "Science"}
        self.assertEqual({2025, 2026}, years)

    def test_staff_transfer_and_attendance_audit(self):
        principal = self.add_account("principal")
        teacher = self.add_account("teacher", **{"class": "8-A"})
        student = self.call(principal, "GET", "portal")["students"]
        student = next(item for item in student if item["id"] == 1)
        marked = {"day": "2026-07-14", "entries": [{"student_id": 1, "status": "Late"}]}
        self.call(principal, "POST", "attendance", marked)
        self.call(principal, "POST", "attendance", marked)
        self.call(principal, "PUT", "students/1", {**student, "class": "8-A", "roll": 20})
        self.call(teacher, "POST", "attendance", marked, status=404)
        snapshot = self.call(teacher, "GET", "portal")
        self.assertFalse(any(item["student_id"] == 1 for item in snapshot["attendance"]))
        self.call(teacher, "POST", "attendance", {**marked, "day": "2026-07-15"})
        history = self.call(principal, "GET", "attendance/audit/2026-07-14")["changes"]
        self.assertEqual(1, len(history))
        self.assertEqual("Principal", history[0]["actor"])
        self.call(teacher, "GET", "attendance/audit/2026-07-14", status=403)
        self.call(principal, "POST", "accounts", {}, status=403)

    def test_admissions_and_fees_access_for_linked_children(self):
        data = {"name": "Demo Student", "class": "7-A", "dob": "2014-07-10", "guardian": "Demo Guardian",
                "email": "guardian@example.com", "phone": "0000000000"}
        accountant = self.add_account("accountant")
        self.call(accountant, "POST", "admissions", data, status=403)
        self.call(self.admin, "POST", "admissions", data)
        self.call(self.admin, "POST", "admissions/1/decision", {
            "status": "Enrolled", "admission": "ENROLL-01", "roll": 25, "class": "7-A",
        })
        self.call(self.admin, "POST", "admissions/1/decision", {"status": "Declined"}, status=409)
        account = self.call(accountant, "GET", "portal")
        self.assertFalse(account["marks"] or account["attendance"] or account["admissions"])
        self.assertNotIn("dob", account["students"][0])
        self.call(accountant, "POST", "attendance", {}, status=403)
        student = next(row["id"] for row in account["students"] if row["admission"] == "ENROLL-01")
        family = self.add_account("parent", student_ids=[1, student])
        charge = {"description": "Tuition", "due_on": "2026-08-01", "amount": 12345}
        for child in (1, student, 2):
            self.call(accountant, "POST", "fees", {**charge, "student_id": child})
        snapshot = self.call(family, "GET", "portal")
        self.assertEqual({1, student}, {row["id"] for row in snapshot["students"]})
        self.assertEqual({1, student}, {row["student_id"] for row in snapshot["fee_charges"]})
        self.assertEqual(2, sum(item["page"] == "fees" for item in snapshot["notifications"]))
        payment = {"paid_on": "2026-07-15", "amount": 6000, "method": "UPI", "reference": "sample-ref"}
        self.call(family, "POST", "fees/1/payments", payment, status=403)
        self.call(accountant, "POST", "fees/1/payments", payment)
        self.call(accountant, "POST", "fees/1/payments", payment, status=409)
        self.call(accountant, "POST", "fees/1/payments", {**payment, "amount": 6400, "reference": "another"}, status=409)
        self.assertEqual(6000, self.call(family, "GET", "portal")["fee_payments"][0]["amount"])
        snapshot = self.call(self.admin, "GET", "portal")
        account_id = next(row["id"] for row in snapshot["accounts"] if row["email"] == "parent@example.com")
        self.call(self.admin, "PUT", f"accounts/{account_id}/children", {"student_ids": [student]})
        fresh = self.call(family, "GET", "portal")
        self.assertEqual([student], [row["id"] for row in fresh["students"]])
        self.assertFalse(fresh["fee_payments"])

    def test_classwork_and_timetable_isolation(self):
        teacher = self.login("teacher@cedargrove.school", server.DEMO_PASSWORD)
        family = self.login("parent@cedargrove.school", server.DEMO_PASSWORD)
        homework = {"class": "7-A", "title": "Fractions", "subject": "Mathematics",
                    "instructions": "Complete questions 1 to 5.", "due_on": "2026-07-20"}
        self.call(teacher, "POST", "homework", {**homework, "class": "8-A"}, status=403)
        self.call(teacher, "POST", "homework", homework)
        self.call(self.admin, "POST", "homework", {**homework, "class": "8-A"})
        period = {"class": "7-A", "weekday": 1, "start_at": "09:00", "end_at": "09:40", "subject": "Mathematics"}
        self.call(teacher, "POST", "timetable", period, status=403)
        self.call(self.admin, "POST", "timetable", period)
        self.call(self.admin, "POST", "timetable", {**period, "start_at": "09:35"}, status=409)
        self.call(self.admin, "POST", "timetable", {**period, "class": "8-A"})
        result = self.call(family, "GET", "portal")
        self.assertEqual(["7-A"], [item["class"] for item in result["homework"]])
        self.assertEqual(["7-A"], [item["class"] for item in result["timetable"]])
