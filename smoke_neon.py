"""Exercise the running Flask app against an isolated, disposable Neon schema."""

import argparse
import base64
import json
import secrets
import subprocess
from contextlib import closing
from threading import Thread
from urllib.request import Request, urlopen

from psycopg import sql
from werkzeug.serving import make_server

from app import app
from school.server import initialize
from school.storage import Postgres, database_url


def smoke(require_realtime=False):
    if not database_url():
        raise SystemExit("DATABASE_URL is required.")
    slug = "smoke-" + secrets.token_hex(8)
    schema = "school_" + slug.replace("-", "_")
    email, password = "smoke@example.com", secrets.token_urlsafe(24)
    http = make_server("127.0.0.1", 0, app)
    worker = Thread(target=http.serve_forever, daemon=True)
    worker.start()

    def call(route, data=None, cookie=""):
        origin = f"http://127.0.0.1:{http.server_port}"
        url = origin + (route if route.startswith("/") else f"/api/s/{slug}/{route}")
        body = json.dumps(data).encode() if data is not None else None
        headers = {"Content-Type": "application/json", "X-School-Request": "1", "Cookie": cookie}
        with urlopen(Request(url, data=body, headers=headers), timeout=20) as response:
            token = response.headers.get("Set-Cookie", "").split(";", 1)[0]
            return json.load(response), token

    initialized = False
    try:
        initialize(False, slug, "Neon Smoke Test", credentials=("Test Administrator", email, password))
        initialized = True
        _, cookie = call("login", {"email": email, "password": password})
        print("Flask + Neon Postgres: login HTTP 200")
        portal, _ = call("portal", cookie=cookie)
        call("students", {
            "admission": "SMOKE-1", "name": "Test Student", "class": "7-A", "roll": 1,
            "dob": "2014-01-01", "guardian": "Test Guardian", "email": "guardian@example.com",
            "phone": "0000000000", "joined": portal["today"],
        }, cookie)
        portal, _ = call("portal", cookie=cookie)
        student = portal["students"][0]["id"]
        call("attendance", {"day": portal["today"], "entries": [{"student_id": student, "status": "Present"}]}, cookie)
        portal, _ = call("portal", cookie=cookie)
        if not any(row["student_id"] == student and row["status"] == "Present" for row in portal["attendance"]):
            raise RuntimeError("Attendance was not persisted.")
        print("Flask + Neon Postgres: student and attendance persisted across HTTP requests")
        call("fees", {"student_id": student, "description": "Smoke fee", "due_on": portal["today"], "amount": 2400}, cookie)
        call("homework", {"class": "7-A", "title": "Smoke assignment", "subject": "Science",
                          "instructions": "Review chapter two.", "due_on": portal["today"]}, cookie)
        family_email, family_password = "family@example.com", secrets.token_urlsafe(24)
        call("accounts", {"name": "Test Family", "role": "parent", "email": family_email,
                          "password": family_password, "student_ids": [student]}, cookie)
        _, family = call("login", {"email": family_email, "password": family_password})
        parent, _ = call("portal", cookie=family)
        if not (parent["fee_charges"][0]["amount"] == 2400 and parent["homework"][0]["class"] == "7-A"):
            raise RuntimeError("Parent portal did not load the linked fee charge and class homework.")
        print("Flask + Neon Postgres: linked parent loaded fee charge and class homework")
        material = {"class": "7-A", "subject": "Science Enrichment", "title": "Chapter review",
                    "body": "Read chapter two.", "visibility": "Published", "confirm_public": "yes",
                    "file_name": "chapter.pdf", "pdf": base64.b64encode(b"%PDF-1.4\nsmoke fixture\n%%EOF\n").decode()}
        call("materials", material, cookie)
        public_route = f"/public/s/{slug}/materials"
        libraries, _ = call(public_route + "?class=7-A")
        item = libraries["materials"][0]
        assert item["subject"] == material["subject"]
        with urlopen(f"http://127.0.0.1:{http.server_port}{public_route}/{item['id']}/pdf", timeout=20) as response:
            assert response.headers["Content-Type"] == "application/pdf"
            assert response.read() == base64.b64decode(material["pdf"])
        print("Flask + Neon Postgres: published class material and PDF loaded without a session")
        live, _ = call("live/notifications", cookie=cookie)
        if live["subscription"]:
            subprocess.run(
                ["node", "school/realtime-smoke.mjs"],
                input=json.dumps({
                    "subscription": live["subscription"], "cookie": cookie,
                    "noticesUrl": f"http://127.0.0.1:{http.server_port}/api/s/{slug}/notices",
                }),
                text=True, check=True, timeout=45,
            )
        elif require_realtime:
            raise RuntimeError("Neon Realtime is not configured or the app did not issue a subscription.")
        else:
            print("Flask + Neon Realtime: service variables unavailable (WebSocket not tested)")
    finally:
        http.shutdown()
        worker.join()
        http.server_close()
        if initialized:
            with closing(Postgres(database_url())) as db, db:
                db.connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-realtime", action="store_true")
    smoke(parser.parse_args().require_realtime)
