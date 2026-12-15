"""Phase 1 integration checks using the real Flask entry point and SQLite."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import app
from school import platform_control, server


class PlatformTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        environment = patch.dict(os.environ, {"DATABASE_URL": "", "POSTGRES_URL": "", "VERCEL": ""})
        environment.start()
        cls.addClassCleanup(environment.stop)
        database = patch.object(server, "DB", Path(folder.name) / "demo.sqlite3")
        database.start()
        cls.addClassCleanup(database.stop)
        platform_control.init_owner("owner@example.com", "Owner", "OwnerExample!123")

    def write(self, client, route, data, method="POST", expected=200):
        response = client.open(route, method=method, json=data, headers={"X-School-Request": "1"})
        self.assertEqual(response.status_code, expected, response.json)
        return response

    def test_owner_onboarding_subscription_and_supervisor_scoping(self):
        owner = app.test_client()
        guest = app.test_client()
        with guest.get("/admin") as page:
            self.assertEqual(page.status_code, 200)
            self.assertIn(b"Platform Admin", page.data)
        self.assertEqual(guest.get("/api/platform/overview").status_code, 401)
        self.write(owner, "/api/platform/login", {"email": "owner@example.com", "password": "OwnerExample!123"})
        common = {"name": "Oak School", "location": "Pune", "plan": "Growth", "status": "Active",
                  "monthly_fee": 4999, "renewal": "", "admin_name": "School Admin",
                  "admin_email": "admin@example.com", "password": "SchoolExample!123"}
        self.write(owner, "/api/platform/schools", {**common, "slug": "oak"})
        self.write(owner, "/api/platform/schools", {**common, "slug": "oak"}, expected=409)
        self.write(owner, "/api/platform/schools", {**common, "slug": "elm", "name": "Elm School", "status": "Trial"})
        self.assertEqual(owner.get("/api/platform/overview").json["mrr"], 4999)
        self.assertEqual(guest.get("/api/s/platform-internal/config").status_code, 404)
        self.assertEqual(owner.get("/api/s/oak/portal").status_code, 401)

        supervisor = app.test_client()
        credentials = {"email": "sup@example.com", "password": "Supervisor!123"}
        self.write(owner, "/api/platform/supervisors", {**credentials, "name": "Supervisor"})
        self.write(owner, "/api/platform/assignments", {"email": credentials["email"], "schools": ["oak"]}, "PUT")
        self.write(supervisor, "/api/platform/login", credentials)
        overview = supervisor.get("/api/platform/overview").json
        self.assertEqual([school["slug"] for school in overview["schools"]], ["oak"])
        self.assertNotIn("monthly_fee", overview["schools"][0])
        self.assertNotIn("mrr", overview)
        self.assertEqual(supervisor.get("/api/platform/metrics/oak").json["students"], 0)
        self.assertEqual(supervisor.get("/api/platform/metrics/elm").status_code, 404)
        self.write(supervisor, "/api/platform/schools", common, expected=403)

        admin = app.test_client()
        password = {"email": common["admin_email"], "password": common["password"]}
        self.write(admin, "/api/s/oak/login", password)
        self.assertEqual(admin.get("/api/platform/overview").status_code, 401)
        self.assertEqual(admin.get("/api/s/elm/portal").status_code, 401)
        self.write(admin, "/api/s/oak/notices", {
            "title": "Test notice", "details": "A school update.", "tag": "General", "audience": "all",
        })
        switches = platform_control.enabled_modules()
        switches["notices"] = False
        self.write(owner, "/api/platform/schools/oak", {**common, "modules": switches}, "PUT")
        snapshot = admin.get("/api/s/oak/portal").json
        self.assertFalse(snapshot["modules"]["notices"])
        self.assertEqual(snapshot["notices"], [])
        self.assertEqual(snapshot["notifications"], [])
        self.write(admin, "/api/s/oak/notices", {}, expected=403)
        self.assertTrue(guest.get("/api/s/elm/config").json["modules"]["notices"])

        self.write(owner, "/api/platform/schools/oak", {**common, "modules": switches, "status": "Suspended"}, "PUT")
        self.assertEqual(admin.get("/api/s/oak/portal").status_code, 403)
        self.write(guest, "/api/s/oak/login", password, expected=403)
        self.assertEqual(owner.get("/api/platform/overview").json["mrr"], 0)
        self.write(owner, "/api/platform/assignments", {"email": credentials["email"], "schools": []}, "PUT")
        self.assertEqual(supervisor.get("/api/platform/metrics/oak").status_code, 404)
