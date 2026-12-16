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

    def test_review_can_be_the_deployment_home(self):
        with patch.dict("os.environ", {"SCHOOL_REVIEW_HOME": "1"}):
            response = app.test_client().get("/")
            self.assertEqual(response.location, "/review/")

    def test_vercel_without_database_opens_the_tour(self):
        environment = dict(os.environ)
        environment.update(VERCEL="1", DATABASE_URL="", POSTGRES_URL="")
        environment.pop("SCHOOL_REVIEW_HOME", None)
        with patch.dict(os.environ, environment, clear=True):
            client = app.test_client()
            self.assertEqual(client.get("/").location, "/review/")
            with client.get("/review/") as response:
                self.assertEqual(response.status_code, 200)
            admin = client.get("/api/platform/overview")
            self.assertEqual(admin.status_code, 503)
            self.assertIn("Database setup is pending", admin.json["error"])
