"""Verify the Vercel Flask entry point and workspace boundaries."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import app
from school import server


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        environment = patch.dict(os.environ, {
            "DATABASE_URL": "", "POSTGRES_URL": "", "VERCEL": "", "SCHOOL_DEMO": "1",
            "SCHOOL_ADMIN_EMAIL": "owner@example.com", "SCHOOL_ADMIN_PASSWORD": "UniqueTest!1234",
        })
        environment.start()
        self.addCleanup(environment.stop)
        database = patch.object(server, "DB", Path(self.folder.name) / "demo.sqlite3")
        database.start()
        self.addCleanup(database.stop)
        server.initialize(True)
        server.initialize(False, "elm", "Elm School")

    def post(self, client, path, data):
        return client.post(path, json=data, headers={"X-School-Request": "1"})

    def test_schools_and_roles(self):
        client = app.test_client()
        with client.get("/s/elm") as response:
            self.assertEqual(response.status_code, 200)
        demo = self.post(client, "/api/s/demo/login", {
            "email": "admin@cedargrove.school", "password": server.DEMO_PASSWORD,
        })
        self.assertEqual(demo.status_code, 200)
        self.assertEqual(client.get("/api/s/elm/portal").status_code, 401)
        self.assertEqual(client.get("/api/s/unknown/config").status_code, 404)
        self.assertEqual(self.post(client, "/api/s/elm/login", {
            "email": "owner@example.com", "password": "UniqueTest!1234",
        }).status_code, 200)
        elm = client.get("/api/s/elm/portal").json
        self.assertEqual(elm["students"], [])
        updated = {
            **elm["workspace"], "name": "Elm International", "theme": "ocean", "classes": "Nursery, 1-A, 1-B",
        }
        self.assertEqual(client.put("/api/s/elm/workspace", json=updated,
                                    headers={"X-School-Request": "1"}).status_code, 200)
        self.assertEqual(client.get("/api/s/elm/config").json["workspace"]["theme"], "ocean")
        self.assertEqual(client.get("/api/s/elm/portal").json["classes"], ["Nursery", "1-A", "1-B"])
        cedar = client.get("/api/s/demo/portal").json
        self.assertEqual(cedar["workspace"]["name"], "Cedar Grove School")
        self.assertEqual(len(cedar["students"]), 12)
        self.assertEqual(client.get("/demo.sqlite3").status_code, 404)
        self.assertEqual(client.put("/api/s/elm/workspace", json=updated).status_code, 403)

        other = app.test_client(use_cookies=False)
        foreign = demo.headers["Set-Cookie"].split(";", 1)[0].replace("school_session_demo=", "school_session_elm=")
        self.assertEqual(other.get("/api/s/elm/portal", headers={"Cookie": foreign}).status_code, 401)

        parent = app.test_client()
        self.assertEqual(self.post(parent, "/api/s/demo/login", {
            "email": "parent@cedargrove.school", "password": server.DEMO_PASSWORD,
        }).status_code, 200)
        self.assertEqual(parent.put("/api/s/demo/workspace", json=updated,
                                    headers={"X-School-Request": "1"}).status_code, 403)

        with patch.dict(os.environ, {"VERCEL": "1"}):
            self.assertEqual(self.post(client, "/api/s/demo/attendance", {}).status_code, 403)
