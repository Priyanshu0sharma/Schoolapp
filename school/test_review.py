"""Ensure the tour is publicly reachable without a tenant connection."""

import os
import unittest
from unittest.mock import patch

from app import app


class ReviewTest(unittest.TestCase):
    def test_public_tour_needs_no_database(self):
        client = app.test_client()
        with patch("school.server.connect", side_effect=AssertionError("Tour touched tenant data")):
            self.assertEqual(client.get("/review").location, "/review/")
            for url in ("/review/", "/review/review.css", "/review/review.js", "/icons.js", "/campus.png"):
                with client.get(url) as response:
                    self.assertEqual(response.status_code, 200, url)
            with client.get("/review/") as response:
                self.assertIn(b"School Management", response.data)
            self.assertEqual(client.get("/review/.env").status_code, 404)

    def test_vercel_without_database_still_opens_school_login(self):
        environment = dict(os.environ)
        environment.update(VERCEL="1", DATABASE_URL="", POSTGRES_URL="", SCHOOL_REVIEW_HOME="1")
        with patch.dict(os.environ, environment, clear=True):
            client = app.test_client()
            with client.get("/") as response:
                self.assertEqual(response.status_code, 200)
                self.assertIsNone(response.location)
                self.assertIn(b"School Workspace", response.data)
            with client.get("/review/") as response:
                self.assertEqual(response.status_code, 200)
            admin = client.get("/api/platform/overview")
            self.assertEqual(admin.status_code, 503)
            self.assertIn("Database setup is pending", admin.json["error"])
            school = client.get("/api/config")
            self.assertEqual(school.status_code, 503)
            self.assertIn("Database setup is pending", school.json["error"])
