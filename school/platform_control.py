"""Platform catalog, permissions, and school provisioning."""

import argparse
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from getpass import getpass

if __package__:
    from . import server
    from .storage import MissingWorkspace, Postgres, connect as storage_connect
else:
    import server
    from storage import MissingWorkspace, Postgres, connect as storage_connect

MODULES = ("attendance", "academics", "notices", "calendar", "notifications", "admissions", "fees",
           "homework", "timetable", "materials")
PLANS = ("Starter", "Growth", "Enterprise")
STATUSES = ("Trial", "Active", "Suspended")
CATALOG = "platform-internal"
MAX_AGE = 8 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS operators (
  email TEXT PRIMARY KEY, name TEXT NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operator_sessions (
  token TEXT PRIMARY KEY, email TEXT NOT NULL REFERENCES operators(email), expires BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS login_attempts (email TEXT NOT NULL, client TEXT NOT NULL, occurred BIGINT NOT NULL);
CREATE TABLE IF NOT EXISTS schools (
  slug TEXT PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL,
  plan TEXT NOT NULL, status TEXT NOT NULL, monthly_fee INTEGER NOT NULL,
  renewal TEXT NOT NULL, modules TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
  email TEXT NOT NULL REFERENCES operators(email), slug TEXT NOT NULL REFERENCES schools(slug),
  PRIMARY KEY(email, slug)
);
"""


@contextmanager
def catalog(create=False, write=False):
    db = storage_connect(CATALOG, server.DB, create=create)
    try:
        with db:
            if not create and write:
                if isinstance(db, Postgres):
                    db.execute("SELECT pg_advisory_xact_lock(hashtext(?))", ("school_platform_internal",))
                else:
                    db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def enabled_modules():
    return dict.fromkeys(MODULES, True)


def decode_school(row):
    return {**dict(row), "modules": {**enabled_modules(), **json.loads(row["modules"])}}


def school_policy(slug, path):
    policy = {"modules": enabled_modules()}
    try:
        with catalog() as db:
            school = db.execute("SELECT status,modules FROM schools WHERE slug=?", (slug,)).fetchone()
    except MissingWorkspace:
        return policy
    if not school:
        return policy
    policy["modules"].update(json.loads(school["modules"]))
    if school["status"] == "Suspended" and path not in ("/api/config", "/api/logout"):
        raise server.ApiError(403, "This school workspace is suspended. Contact the school office.")
    area = path.split("/")[2]
    feature = {"attendance": "attendance", "marks": "academics", "notices": "notices",
               "events": "calendar", "notifications": "notifications", "admissions": "admissions", "fees": "fees",
               "homework": "homework", "timetable": "timetable", "materials": "materials"}.get(area)
    if feature and not policy["modules"][feature]:
        raise server.ApiError(403, "This module is disabled for your school.")
    return policy


def operator_details(user):
    return {key: user[key] for key in ("email", "name", "role")}


def owner_only(user):
    if user["role"] != "owner":
        raise server.ApiError(403, "Only the platform owner can make this change.")


def login(db, data, client):
    email = server.email_field(data)
    password = data.get("password")
    if not isinstance(password, str) or len(password) > 128:
        raise server.ApiError(400, "Enter your password.")
    now = int(time.time())
    db.execute("DELETE FROM login_attempts WHERE occurred < ?", (now - 300,))
    count = db.execute("SELECT count(*) AS total FROM login_attempts WHERE email=? OR client=?",
                       (email, client)).fetchone()["total"]
    if count >= 20:
        raise server.ApiError(429, "Too many sign-in attempts. Try again in five minutes.")
    user = db.execute("SELECT * FROM operators WHERE email=?", (email,)).fetchone()
    salt = user["password"].split(":")[0] if user else "0" * 32
    candidate = server.password_hash(password, salt)
    if not user or not hmac.compare_digest(candidate, user["password"]):
        db.execute("INSERT INTO login_attempts VALUES(?,?,?)", (email, client, now))
        db.commit()
        raise server.ApiError(401, "Email or password is incorrect.")
    db.execute("DELETE FROM operator_sessions WHERE expires<=?", (now,))
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO operator_sessions VALUES(?,?,?)", (server.token_hash(token), email, now + MAX_AGE))
    return {"user": operator_details(user)}, token


def catalog_rows(db, user):
    if user["role"] == "owner":
        return server.rows(db, "SELECT * FROM schools ORDER BY name,slug")
    return server.rows(db, """SELECT s.* FROM schools s JOIN assignments a ON a.slug=s.slug
                              WHERE a.email=? ORDER BY s.name,s.slug""", (user["email"],))


def overview(db, user):
    schools = [decode_school(row) for row in catalog_rows(db, user)]
    owner = user["role"] == "owner"
    counts = {status: sum(item["status"] == status for item in schools) for status in STATUSES}
    plans = {plan: sum(item["plan"] == plan for item in schools) for plan in PLANS}
    data = {"user": operator_details(user), "schools": schools, "counts": counts, "plans": plans}
    if owner:
        supervisors = server.rows(db, "SELECT email,name FROM operators WHERE role='supervisor' ORDER BY name,email")
        assignments = server.rows(db, "SELECT email,slug FROM assignments ORDER BY slug")
        by_email = {item["email"]: [] for item in supervisors}
        for entry in assignments:
            by_email[entry["email"]].append(entry["slug"])
        data["supervisors"] = [{**item, "schools": by_email[item["email"]]} for item in supervisors]
        data["mrr"] = sum(school["monthly_fee"] for school in schools if school["status"] == "Active")
    else:
        data["schools"] = [{key: value for key, value in school.items()
                            if key not in ("monthly_fee", "renewal")} for school in schools]
    return data


def metrics(db, user, slug):
    if user["role"] != "owner" and not db.execute(
            "SELECT 1 FROM assignments WHERE email=? AND slug=?", (user["email"], slug)).fetchone():
        raise server.ApiError(404, "School not found.")
    school = db.execute("SELECT modules FROM schools WHERE slug=?", (slug,)).fetchone()
    if not school:
        raise server.ApiError(404, "School not found.")
    modules = decode_school(school)["modules"]
    with server.closing(server.connect(slug)) as tenant, tenant:
        student_count = tenant.execute("SELECT count(*) AS total FROM students").fetchone()["total"]
        staff = server.rows(tenant, "SELECT role,count(*) AS total FROM accounts GROUP BY role ORDER BY role")
        attendance = None
        results = None
        if modules["attendance"]:
            since = (server.school_day() - server.timedelta(days=29)).isoformat()
            attendance = dict(tenant.execute("""
                SELECT count(*) AS recorded, COALESCE(sum(CASE WHEN status IN ('Present','Late') THEN 1 ELSE 0 END),0) AS attended
                FROM attendance WHERE day>=? AND day<=? AND status!='Excused'
            """, (since, server.school_day().isoformat())).fetchone())
        if modules["academics"]:
            results = dict(tenant.execute("""
                SELECT count(*) AS published, COALESCE(sum(score),0) AS score,
                COALESCE(sum(maximum),0) AS maximum FROM marks WHERE published=1
            """).fetchone())
    return {"students": student_count, "accounts": staff, "attendance": attendance, "results": results}


def subscription(data):
    renewal = server.field(data, "renewal", 10, optional=True)
    if renewal:
        renewal = server.date_field(data, "renewal")
    return (server.choice(data, "plan", PLANS), server.choice(data, "status", STATUSES),
            server.integer(data, "monthly_fee", 0, 10000000), renewal)


def add_school(db, data):
    slug = server.school_slug(data.get("slug"))
    if slug == "demo":
        raise server.ApiError(400, "The demo workspace name is reserved.")
    name = server.field(data, "name", 75)
    location = server.field(data, "location", 100, optional=True)
    values = subscription(data)
    password = server.password_field({"password": data.get("password")})
    if password == server.DEMO_PASSWORD:
        raise server.ApiError(400, "Use a unique administrator password.")
    credentials = (server.field(data, "admin_name", 120), server.email_field({"email": data.get("admin_email")}), password)
    if db.execute("SELECT 1 FROM schools WHERE slug=?", (slug,)).fetchone():
        raise server.ApiError(409, "This school workspace already exists.")
    insert_school(db, slug, name, location, values)
    server.initialize(False, slug, name, credentials=credentials, location=location)


def insert_school(db, slug, name, location, values):
    db.execute("INSERT INTO schools VALUES(?,?,?,?,?,?,?,?,?)",
               (slug, name, location, *values, json.dumps(enabled_modules()), server.school_day().isoformat()))


def save_policy(db, slug, data):
    if not db.execute("SELECT 1 FROM schools WHERE slug=?", (slug,)).fetchone():
        raise server.ApiError(404, "School not found.")
    modules = data.get("modules")
    if not isinstance(modules, dict) or set(modules) != set(MODULES) or any(type(value) is not bool for value in modules.values()):
        raise server.ApiError(400, "Provide a setting for every module.")
    db.execute("UPDATE schools SET plan=?,status=?,monthly_fee=?,renewal=?,modules=? WHERE slug=?",
               (*subscription(data), json.dumps(modules), slug))


def add_supervisor(db, data):
    email = server.email_field(data)
    if db.execute("SELECT 1 FROM operators WHERE email=?", (email,)).fetchone():
        raise server.ApiError(409, "This email already has a platform account.")
    db.execute("INSERT INTO operators VALUES(?,?,?,?)",
               (email, server.field(data, "name"), server.password_hash(server.password_field(data)), "supervisor"))


def set_assignments(db, data):
    email = server.email_field(data)
    if not db.execute("SELECT 1 FROM operators WHERE email=? AND role='supervisor'", (email,)).fetchone():
        raise server.ApiError(404, "Supervisor not found.")
    slugs = data.get("schools")
    if not isinstance(slugs, list) or len(slugs) > 10000:
        raise server.ApiError(400, "Select schools for this supervisor.")
    valid = {row["slug"] for row in db.execute("SELECT slug FROM schools")}
    if any(not isinstance(slug, str) or slug not in valid for slug in slugs):
        raise server.ApiError(400, "Select valid schools.")
    db.execute("DELETE FROM assignments WHERE email=?", (email,))
    db.executemany("INSERT INTO assignments VALUES(?,?)", [(email, slug) for slug in dict.fromkeys(slugs)])


def dispatch(method, route, data, token, client):
    try:
        with catalog(write=method != "GET") as db:
            if (method, route) == ("POST", "login"):
                return login(db, data, client)
            hashed = server.token_hash(token)
            user = db.execute("""SELECT o.* FROM operators o JOIN operator_sessions s ON s.email=o.email
                                 WHERE s.token=? AND s.expires>?""", (hashed, int(time.time()))).fetchone()
            if not user:
                raise server.ApiError(401, "Please sign in.")
            if (method, route) == ("POST", "logout"):
                db.execute("DELETE FROM operator_sessions WHERE token=?", (hashed,))
                return {"ok": True}, ""
            if (method, route) == ("GET", "overview"):
                return overview(db, user), None
            if method == "GET" and route.startswith("metrics/"):
                return metrics(db, user, server.school_slug(route.removeprefix("metrics/"))), None
            owner_only(user)
            if (method, route) == ("POST", "schools"):
                add_school(db, data)
            elif method == "PUT" and route.startswith("schools/"):
                save_policy(db, server.school_slug(route.removeprefix("schools/")), data)
            elif (method, route) == ("POST", "supervisors"):
                add_supervisor(db, data)
            elif (method, route) == ("PUT", "assignments"):
                set_assignments(db, data)
            else:
                raise server.ApiError(404, "Action not found.")
            return {"ok": True}, None
    except MissingWorkspace:
        raise server.ApiError(503, "Platform setup is required. Run the owner setup command.") from None
    except sqlite3.IntegrityError:
        raise server.ApiError(409, "The record already exists.") from None


def init_owner(email, name, password):
    email = server.email_field({"email": email})
    name = server.field({"name": name}, "name")
    password = server.password_field({"password": password})
    if password == server.DEMO_PASSWORD:
        raise server.ApiError(400, "Use a unique owner password.")
    with catalog(create=True) as db:
        db.executescript(SCHEMA)
        if not isinstance(db, Postgres):
            db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM operators WHERE role='owner'").fetchone():
            raise server.ApiError(409, "The platform owner has already been configured.")
        db.execute("INSERT INTO operators VALUES(?,?,?,?)", (email, name, server.password_hash(password), "owner"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("init-owner")
    setup.add_argument("--email", required=True)
    setup.add_argument("--name", required=True)
    register = commands.add_parser("register-existing")
    register.add_argument("slug")
    args = parser.parse_args()
    try:
        if args.command == "init-owner":
            password = os.environ.get("PLATFORM_OWNER_PASSWORD") or getpass("Platform owner password: ")
            init_owner(args.email, args.name, password)
            print("Platform owner is ready. Sign in at /admin.")
        else:
            slug = server.school_slug(args.slug)
            if slug == "demo":
                raise server.ApiError(400, "The demo workspace is reserved.")
            with catalog(write=True) as db:
                if db.execute("SELECT 1 FROM schools WHERE slug=?", (slug,)).fetchone():
                    raise server.ApiError(409, "This school is already registered.")
                with server.closing(server.connect(slug)) as tenant, tenant:
                    school = server.workspace_settings(tenant)
                insert_school(db, slug, school["name"], school["location"], ("Starter", "Trial", 0, ""))
            print(f"Registered /s/{slug}.")
    except (server.ApiError, MissingWorkspace) as error:
        parser.exit(1, getattr(error, "message", "Workspace or platform catalog not found.") + "\n")


if __name__ == "__main__":
    main()
