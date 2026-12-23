"""Local school portal HTTP API and SQLite storage."""

import argparse
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .storage import MissingWorkspace, Postgres, SLUG, connect as workspace_connect, database_url
    from .workspace_schema import MARK_YEAR, upgrade
except ImportError:
    from storage import MissingWorkspace, Postgres, SLUG, connect as workspace_connect, database_url
    from workspace_schema import MARK_YEAR, upgrade

ROOT = Path(__file__).resolve().parent
DB = ROOT / "demo.sqlite3"
SESSION_AGE = 8 * 3600
IST = timezone(timedelta(hours=5, minutes=30))
CLASSES = ["6-A", "6-B", "7-A", "8-A", "9-A", "10-A"]
DEMO_PASSWORD = "CedarDemo!26"
LEADERS = ("admin", "principal", "vice_principal")
ACADEMIC_STAFF = (*LEADERS, "teacher")
FINANCE_STAFF = (*LEADERS, "accountant")
SCHEMA = """
CREATE TABLE IF NOT EXISTS workspace (
  id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL, location TEXT NOT NULL,
  email TEXT NOT NULL, phone TEXT NOT NULL, address TEXT NOT NULL,
  academic_year TEXT NOT NULL, theme TEXT NOT NULL, logo TEXT NOT NULL, classes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
  id INTEGER PRIMARY KEY, admission TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  class TEXT NOT NULL, roll INTEGER NOT NULL, dob TEXT NOT NULL,
  guardian TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL,
  address TEXT NOT NULL, joined TEXT NOT NULL, notes TEXT NOT NULL,
  UNIQUE(class, roll)
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL, role TEXT NOT NULL, scope TEXT NOT NULL,
  student_id INTEGER REFERENCES students(id)
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES accounts(id), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attendance (
  student_id INTEGER REFERENCES students(id), day TEXT, status TEXT NOT NULL,
  PRIMARY KEY(student_id, day)
);
CREATE TABLE IF NOT EXISTS marks (
  id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES students(id),
  exam TEXT NOT NULL, subject TEXT NOT NULL, score INTEGER NOT NULL, maximum INTEGER NOT NULL,
  day TEXT NOT NULL, remarks TEXT NOT NULL, published INTEGER NOT NULL,
  UNIQUE(student_id, exam, subject)
);
CREATE TABLE IF NOT EXISTS notices (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, details TEXT NOT NULL,
  tag TEXT NOT NULL, audience TEXT NOT NULL, day TEXT NOT NULL, author TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, type TEXT NOT NULL, start TEXT NOT NULL,
  "end" TEXT NOT NULL, location TEXT NOT NULL, details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, details TEXT NOT NULL, created TEXT NOT NULL,
  audience TEXT NOT NULL, student_id INTEGER REFERENCES students(id), page TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notification_reads (
  user_id INTEGER REFERENCES accounts(id), notification_id INTEGER REFERENCES notifications(id),
  PRIMARY KEY(user_id, notification_id)
);
CREATE TABLE IF NOT EXISTS login_attempts (client TEXT NOT NULL, occurred INTEGER NOT NULL);
"""


class ApiError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def school_day():
    return datetime.now(IST).date()


def connect(slug="demo", create=False):
    return workspace_connect(slug, DB, create)


def workspace_settings(db):
    row = db.execute("SELECT * FROM workspace WHERE id=1").fetchone()
    if row is None:
        raise ApiError(503, "This school workspace has not been configured.")
    workspace = dict(row)
    workspace["classes"] = json.loads(workspace["classes"])
    return workspace


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000)
    return f"{salt}:{key.hex()}"


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def rows(db, query, params=()):
    return [dict(row) for row in db.execute(query, params)]


def notify(db, title, details, page, audience="all", student=None):
    db.execute(
        "INSERT INTO notifications(title,details,created,audience,student_id,page) VALUES(?,?,?,?,?,?)",
        (title, details, datetime.now(IST).isoformat(timespec="seconds"), audience, student, page),
    )


def initialize(demo, slug="demo", name="Cedar Grove School", *, credentials=None, location=""):
    with closing(connect(slug, create=True)) as db, db:
        if isinstance(db, Postgres):
            schema = SCHEMA.replace("id INTEGER PRIMARY KEY,", "id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,")
            db.executescript(schema)
        else:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
        today = school_day()
        year = today.year - int(today.month < 4)
        db.execute("INSERT INTO workspace VALUES(1,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
            (name, "Pune, Maharashtra" if demo else location, "", "", "", f"{year} / {year + 1}",
            "forest", "", json.dumps(CLASSES)))
        if db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            if credentials:
                raise ApiError(409, "This school workspace already exists.")
            return
        if not demo:
            if credentials:
                display_name, email, password = credentials
            else:
                display_name = "School Administrator"
                email = os.environ.get("SCHOOL_ADMIN_EMAIL", "")
                password = os.environ.get("SCHOOL_ADMIN_PASSWORD", "")
            if len(password) < 12 or password == DEMO_PASSWORD:
                raise SystemExit("Set SCHOOL_ADMIN_PASSWORD to a unique password with at least 12 characters.")
            email = email_field({"email": email})
            db.execute("INSERT INTO accounts(name,email,password,role,scope,student_id) VALUES(?,?,?,?,?,NULL)",
                       (display_name, email, password_hash(password), "admin", ""))
            return
        names = [
            ("Aarav Sharma", "7-A", "Neha Sharma"), ("Diya Patel", "7-A", "Rohan Patel"),
            ("Ishaan Mehta", "7-A", "Kavita Mehta"), ("Myra Kapoor", "7-A", "Anil Kapoor"),
            ("Kabir Verma", "8-A", "Priya Verma"), ("Anaya Rao", "8-A", "Vivek Rao"),
            ("Vihaan Shah", "8-A", "Ritika Shah"), ("Sana Khan", "8-A", "Imran Khan"),
            ("Riya Nair", "6-A", "Rekha Nair"), ("Arjun Das", "6-A", "Amit Das"),
            ("Meher Singh", "9-A", "Jaspreet Singh"), ("Neil Joshi", "9-A", "Maya Joshi"),
        ]
        days = [today - timedelta(days=i) for i in range(1, 38)]
        days = [day for day in days if day.weekday() < 5]
        rolls = {}
        for i, (name, group, guardian) in enumerate(names, 1):
            rolls[group] = rolls.get(group, 0) + 1
            year = today.year - (int(group.split("-")[0]) + 5)
            db.execute("INSERT INTO students VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
                i, f"CG-{1000+i}", name, group, rolls[group], f"{year}-05-{i+10:02}", guardian,
                f"guardian{i}@example.com", f"000000{i:04}", "Pune, Maharashtra",
                f"{today.year - 1}-04-01", "",
            ))
            db.executemany("INSERT INTO attendance VALUES(?,?,?)", [
                (i, day.isoformat(), "Absent" if (i + n * 3) % 23 == 0 else
                 "Late" if (i * 3 + n) % 29 == 0 else "Present")
                for n, day in enumerate(days)
            ])
            for j, subject in enumerate(("English", "Mathematics", "Science", "Social Studies", "Hindi")):
                db.execute("INSERT INTO marks(student_id,exam,subject,score,maximum,day,remarks,published) VALUES(?,?,?,?,?,?,?,?)", (
                    i, "Term 1", subject, 68 + (i * 8 + j * 13) % 31, 100,
                    (today - timedelta(days=10)).isoformat(), "", 1,
                ))
        accounts = [
            ("Ananya Rao", "admin@cedargrove.school", "admin", "", None),
            ("Rohan Mehta", "teacher@cedargrove.school", "teacher", "7-A", None),
            ("Neha Sharma", "parent@cedargrove.school", "parent", "", 1),
        ]
        for name, email, role, scope, student in accounts:
            db.execute("INSERT INTO accounts(name,email,password,role,scope,student_id) VALUES(?,?,?,?,?,?)",
                       (name, email, password_hash(DEMO_PASSWORD), role, scope, student))
        notices = [
            ("Term 2 assessment schedule", "Term 2 assessments begin next week. Check the subject schedule with your class teacher.", "Academic"),
            ("Parent-teacher meetings", "Meet your class teacher to discuss attendance and academic progress. Please contact the school office for a slot.", "Meeting"),
            ("Winter break reminder", "The school office will share the reopening schedule before the winter break.", "Holiday"),
        ]
        for i, (title, details, tag) in enumerate(notices):
            db.execute("INSERT INTO notices(title,details,tag,audience,day,author) VALUES(?,?,?,?,?,?)", (
                title, details, tag, "all", (today - timedelta(days=i)).isoformat(), "School Office",
            ))
            notify(db, title, details, "notices")
        for title, kind, offset, length, location, details in [
            ("Parent-teacher meetings", "Meeting", 3, 0, "Main Hall", "Meet class teachers during scheduled appointments."),
            ("Term 2 assessments", "Exam", 6, 2, "Classrooms", "Bring stationery and arrive 15 minutes early."),
            ("Winter break", "Holiday", 12, 6, "", "School campus closed for students."),
        ]:
            start = today + timedelta(days=offset)
            end = start + timedelta(days=length)
            db.execute('INSERT INTO events(title,type,start,"end",location,details) VALUES(?,?,?,?,?,?)',
                       (title, kind, start.isoformat(), end.isoformat(), location, details))
        if isinstance(db, Postgres):
            db.execute("SELECT setval(pg_get_serial_sequence('students','id'), (SELECT max(id) FROM students))")


def public_account(user):
    return {key: user[key] for key in ("id", "name", "role", "email", "scope", "student_id")}


def require(user, *roles):
    if user["role"] not in roles:
        raise ApiError(403, "You do not have permission to make this change.")


def student_scope(user):
    if user["role"] == "parent":
        return "id IN (SELECT student_id FROM parent_students WHERE account_id=?)", (user["id"],)
    if user["role"] == "teacher":
        return "class = ?", (user["scope"],)
    return ("1=1", ()) if user["role"] in FINANCE_STAFF else ("1=0", ())


def accessible_student(db, user, student_id):
    where, args = student_scope(user)
    student = db.execute(f"SELECT * FROM students WHERE id = ? AND ({where})", (student_id, *args)).fetchone()
    if student is None:
        raise ApiError(404, "Student record not found.")
    return student


def check_teacher_placement(db, user, student_id, day):
    if user["role"] != "teacher":
        return
    placement = db.execute("""SELECT class FROM student_placements WHERE student_id=? AND effective_on<=?
                              ORDER BY effective_on DESC LIMIT 1""", (student_id, day)).fetchone()
    if not placement or placement["class"] != user["scope"]:
        raise ApiError(404, "Student was not in your class on that date.")


def visible_notifications(db, user):
    return rows(db, """
        SELECT n.*, CASE WHEN r.user_id IS NULL THEN 0 ELSE 1 END AS read
        FROM notifications n LEFT JOIN notification_reads r
        ON n.id = r.notification_id AND r.user_id = ?
        WHERE (n.audience = 'all' OR n.audience = ? OR (n.audience='teacher' AND ? IN ('principal','vice_principal')))
          AND (n.student_id IS NULL OR EXISTS (
            SELECT 1 FROM parent_students p WHERE p.account_id=? AND p.student_id=n.student_id
          ))
        ORDER BY n.id DESC
    """, (user["id"], user["role"], user["role"], user["id"]))


def portal_data(db, user, modules):
    where, args = student_scope(user)
    student_query = f"SELECT id FROM students WHERE {where}"
    published = "AND published = 1" if user["role"] == "parent" else ""
    columns = ("id,admission,name,class,roll,dob,guardian,email,phone,address,joined"
               if user["role"] == "parent" else "*")
    academic = user["role"] != "accountant"
    if not academic:
        columns = "id,admission,name,class,roll"
    workspace = workspace_settings(db)
    date_scope = ""
    date_args = args
    placement_columns, placement_args = "*", args
    if user["role"] == "teacher":
        date_scope = """AND (SELECT p.class FROM student_placements p WHERE p.student_id=r.student_id AND p.effective_on<=r.day
                            ORDER BY p.effective_on DESC LIMIT 1)=?"""
        date_args = (*args, user["scope"])
        placement_columns = """student_id,effective_on, CASE WHEN class=? THEN class END AS class,
                               CASE WHEN class=? THEN roll END AS roll"""
        placement_args = (user["scope"], user["scope"], *args)
    data = {
        "user": public_account(user),
        "today": school_day().isoformat(),
        "classes": workspace["classes"],
        "workspace": workspace,
        "students": rows(db, f"SELECT {columns} FROM students WHERE {where} ORDER BY class,roll", args),
        "attendance": rows(db, f"SELECT r.* FROM attendance r WHERE student_id IN ({student_query}) {date_scope} ORDER BY day DESC", date_args)
                      if academic and modules["attendance"] else [],
        "marks": rows(db, f"""SELECT r.*, {MARK_YEAR} AS academic_year FROM marks r
                            WHERE student_id IN ({student_query}) {date_scope} {published} ORDER BY day DESC,id DESC""", date_args)
                 if academic and modules["academics"] else [],
        "placements": rows(db, f"""SELECT {placement_columns} FROM student_placements
                                  WHERE student_id IN ({student_query}) ORDER BY effective_on DESC""", placement_args) if academic else [],
        "notices": rows(db, "SELECT * FROM notices WHERE audience IN ('all',?) OR ? = 1 ORDER BY id DESC",
                        (user["role"], int(user["role"] in LEADERS))),
        "events": rows(db, "SELECT * FROM events ORDER BY start,id"),
        "notifications": visible_notifications(db, user),
    }
    if user["role"] == "admin":
        data["accounts"] = rows(db, "SELECT id,name,email,role,scope,student_id FROM accounts ORDER BY role,name")
        links = {}
        for row in rows(db, "SELECT * FROM parent_students ORDER BY student_id"):
            links.setdefault(row["account_id"], []).append(row["student_id"])
        for account in data["accounts"]:
            if account["role"] == "parent":
                account["student_ids"] = links.get(account["id"], [])
    return data


def field(data, name, limit=120, optional=False):
    value = data.get(name, "")
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ApiError(400, f"Invalid {name.replace('_', ' ')}.")
    value = value.strip()
    if not value and not optional:
        raise ApiError(400, f"Enter {name.replace('_', ' ')}.")
    return value


def choice(data, key, options):
    value = field(data, key)
    if value not in options:
        raise ApiError(400, f"Choose a valid {key}.")
    return value


def integer(data, name, minimum=1, maximum=999999999):
    value = data.get(name)
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,10}", str(value)):
        raise ApiError(400, f"Enter a whole number for {name}.")
    value = int(value)
    if not minimum <= value <= maximum:
        raise ApiError(400, f"{name.capitalize()} must be between {minimum} and {maximum}.")
    return value


def date_field(data, key):
    value = field(data, key, 10)
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise ApiError(400, f"Enter a valid date for {key}.")


def email_field(data):
    value = field(data, "email", 150).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ApiError(400, "Enter a valid email address.")
    return value


def password_field(data):
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ApiError(400, "Use a password between 12 and 128 characters.")
    return password


def save_record(db, table, record, values):
    columns = tuple(values)
    quoted = [f'"{key}"' for key in columns]
    if record is None:
        db.execute(
            f"INSERT INTO {table} ({','.join(quoted)}) VALUES ({','.join('?' for _ in columns)})",
            tuple(values.values()),
        )
    else:
        updated = db.execute(
            f"UPDATE {table} SET {','.join(f'{key}=?' for key in quoted)} WHERE id=?",
            (*values.values(), record),
        )
        if not updated.rowcount:
            raise ApiError(404, "Record not found.")


def save_student(db, user, data, record):
    require(user, *LEADERS)
    dob = date_field(data, "dob")
    joined = date_field(data, "joined")
    if not dob < joined <= school_day().isoformat():
        raise ApiError(400, "Check the date of birth and enrollment date.")
    original = accessible_student(db, user, record) if record else None
    values = {
        "admission": field(data, "admission", 35).upper(), "name": field(data, "name"),
        "class": choice(data, "class", workspace_settings(db)["classes"]), "roll": integer(data, "roll", 1, 999),
        "dob": dob, "guardian": field(data, "guardian"), "email": email_field(data),
        "phone": field(data, "phone", 30), "address": field(data, "address", 300, True),
        "joined": joined, "notes": field(data, "notes", 1200, True),
    }
    if original and original["joined"] != joined:
        if db.execute("""SELECT 1 FROM attendance WHERE student_id=? AND day<?
                         UNION ALL SELECT 1 FROM marks WHERE student_id=? AND day<? LIMIT 1""",
                      (record, joined, record, joined)).fetchone():
            raise ApiError(400, "Enrollment date cannot be after an existing attendance or result record.")
        first = db.execute("SELECT MIN(effective_on) AS day FROM student_placements WHERE student_id=?", (record,)).fetchone()["day"]
        if db.execute("SELECT 1 FROM student_placements WHERE student_id=? AND source='transfer'", (record,)).fetchone():
            raise ApiError(400, "Enrollment date is fixed after a class transfer.")
        db.execute("UPDATE student_placements SET effective_on=? WHERE student_id=? AND effective_on=?",
                   (joined, record, first))
    save_record(db, "students", record, values)
    if original is None:
        record = db.execute("SELECT id FROM students WHERE admission=?", (values["admission"],)).fetchone()["id"]
        db.execute("INSERT INTO student_placements VALUES(?,?,?,?,?)",
                   (record, joined, values["class"], values["roll"], "enrolled"))
    elif (original["class"], original["roll"]) != (values["class"], values["roll"]):
        db.execute("""INSERT INTO student_placements VALUES(?,?,?,?,?)
                      ON CONFLICT(student_id,effective_on) DO UPDATE SET class=excluded.class,roll=excluded.roll""",
                   (record, school_day().isoformat(), values["class"], values["roll"], "transfer"))
    return record


def save_attendance(db, user, data):
    require(user, *ACADEMIC_STAFF)
    day = date_field(data, "day")
    if day > school_day().isoformat():
        raise ApiError(400, "Attendance cannot be recorded for a future date.")
    if db.execute("""SELECT 1 FROM events WHERE type='Holiday' AND start<=? AND "end">=? LIMIT 1""",
                  (day, day)).fetchone():
        raise ApiError(400, "Attendance is closed for this school holiday.")
    entries = data.get("entries")
    if not isinstance(entries, list) or not 1 <= len(entries) <= 500:
        raise ApiError(400, "Select attendance for at least one student.")
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ApiError(400, "Invalid attendance entry.")
        student = accessible_student(db, user, integer(entry, "student_id"))
        if student["id"] in seen:
            raise ApiError(400, "Each student can appear only once in a daily register.")
        seen.add(student["id"])
        if day < student["joined"]:
            raise ApiError(400, f"{student['name']} was not enrolled on that date.")
        check_teacher_placement(db, user, student["id"], day)
        status = choice(entry, "status", ("Present", "Absent", "Late", "Excused"))
        previous = db.execute("SELECT status FROM attendance WHERE student_id=? AND day=?",
                              (student["id"], day)).fetchone()
        old_status = previous["status"] if previous else None
        if "previous_status" in entry and entry["previous_status"] != old_status:
            raise ApiError(409, "An attendance record changed. Reload the register and review your edits.")
        if status == old_status:
            continue
        db.execute("""INSERT INTO attendance VALUES(?,?,?) ON CONFLICT(student_id,day)
                      DO UPDATE SET status=excluded.status""", (student["id"], day, status))
        db.execute("INSERT INTO attendance_changes VALUES(?,?,?,?,?,?)",
                   (student["id"], day, old_status, status, datetime.now(IST).isoformat(timespec="microseconds"), user["id"]))
        title = "Attendance corrected" if old_status is not None else "Attendance update"
        notify(db, title, f"{student['name']} was marked {status.lower()} on {day}.",
               "attendance", "parent", student["id"])


def save_mark(db, user, data, record):
    require(user, *ACADEMIC_STAFF)
    previous = None
    if record is not None:
        previous = db.execute("SELECT * FROM marks WHERE id=?", (record,)).fetchone()
        if previous is None:
            raise ApiError(404, "Mark record not found.")
        accessible_student(db, user, previous["student_id"])
        check_teacher_placement(db, user, previous["student_id"], previous["day"])
    student = accessible_student(db, user, integer(data, "student_id"))
    if previous and student["id"] != previous["student_id"]:
        raise ApiError(400, "A mark stays linked to its original student.")
    maximum = integer(data, "maximum", 1, 1000)
    exam = field(data, "exam", 80)
    subject = field(data, "subject", 80)
    score = integer(data, "score", 0, maximum)
    published = int(choice(data, "visibility", ("Draft", "Published")) == "Published")
    day = date_field(data, "day")
    if not student["joined"] <= day <= school_day().isoformat():
        raise ApiError(400, "Result date must be between enrollment and today.")
    check_teacher_placement(db, user, student["id"], day)
    save_record(db, "marks", record, {
        "student_id": student["id"], "exam": exam, "subject": subject,
        "score": score, "maximum": maximum, "day": day,
        "remarks": field(data, "remarks", 600, True), "published": published,
    })
    if published and (previous is None or not previous["published"] or
                      (score, maximum, exam, subject) != tuple(previous[k] for k in ("score", "maximum", "exam", "subject"))):
        notify(db, "Marksheet updated", f"{subject} results are available for {student['name']}.",
               "academics", "parent", student["id"])


def save_notice(db, user, data, record):
    require(user, *LEADERS)
    title = field(data, "title")
    details = field(data, "details", 3000)
    tag = choice(data, "tag", ("Academic", "Important", "Meeting", "Holiday", "General"))
    audience = choice(data, "audience", ("all", "teacher", "parent"))
    values = {"title": title, "details": details, "tag": tag, "audience": audience}
    if record is None:
        values.update(day=school_day().isoformat(), author=user["name"])
    save_record(db, "notices", record, values)
    notify(db, title, "New school notice." if record is None else "A school notice was updated.",
           "notices", audience)


def save_event(db, user, data, record):
    require(user, *LEADERS)
    title = field(data, "title")
    start = date_field(data, "start")
    end = date_field(data, "end")
    if end < start:
        raise ApiError(400, "End date must be on or after the start date.")
    save_record(db, "events", record, {
        "title": title, "type": choice(data, "type", ("Holiday", "Exam", "Meeting", "Activity")),
        "start": start, "end": end, "location": field(data, "location", 120, True),
        "details": field(data, "details", 3000),
    })
    notify(db, title, f"School calendar { 'updated' if record else 'event added' } for {start}.", "calendar")


def parent_links(db, user, data):
    values = data.get("student_ids", [data.get("student_id")])
    if not isinstance(values, list) or not 1 <= len(values) <= 20:
        raise ApiError(400, "Link between 1 and 20 students.")
    students = sorted({integer({"student_id": value}, "student_id") for value in values})
    for student in students:
        accessible_student(db, user, student)
    return students


def set_parent_links(db, account, students):
    db.execute("UPDATE accounts SET student_id=? WHERE id=?", (students[0], account))
    db.execute("DELETE FROM parent_students WHERE account_id=?", (account,))
    db.executemany("INSERT INTO parent_students VALUES(?,?)", [(account, student) for student in students])


def save_account(db, user, data):
    require(user, "admin")
    role = choice(data, "role", ("principal", "vice_principal", "teacher", "accountant", "parent"))
    scope = choice(data, "class", workspace_settings(db)["classes"]) if role == "teacher" else ""
    students = parent_links(db, user, data) if role == "parent" else []
    email = email_field(data)
    save_record(db, "accounts", None, {
        "name": field(data, "name"), "email": email, "role": role,
        "scope": scope, "student_id": None, "password": password_hash(password_field(data)),
    })
    if students:
        account = db.execute("SELECT id FROM accounts WHERE email=?", (email,)).fetchone()["id"]
        set_parent_links(db, account, students)


def change_password(db, account, data, self_service):
    if self_service:
        current = data.get("current", "")
        if not isinstance(current, str) or len(current) > 128 or not hmac.compare_digest(
                password_hash(current, account["password"].split(":")[0]), account["password"]):
            raise ApiError(400, "Current password is incorrect.")
    db.execute("UPDATE accounts SET password=? WHERE id=?", (password_hash(password_field(data)), account["id"]))
    db.execute("DELETE FROM sessions WHERE user_id=?", (account["id"],))


def save_workspace(db, user, data):
    require(user, "admin")
    classes = list(dict.fromkeys(item.strip() for item in field(data, "classes", 700).split(",") if item.strip()))
    if not 1 <= len(classes) <= 50 or any(len(item) > 24 for item in classes):
        raise ApiError(400, "Enter up to 50 class names, each at most 24 characters.")
    used = rows(db, """SELECT class AS name FROM students UNION SELECT scope AS name FROM accounts WHERE role='teacher'
                      UNION SELECT class AS name FROM timetable""")
    if missing := sorted({row["name"] for row in used} - set(classes)):
        raise ApiError(400, "Reassign these classes before removing them: " + ", ".join(missing))
    logo = data.get("logo", "")
    if not isinstance(logo, str) or len(logo) > 90000:
        raise ApiError(400, "School logo is too large.")
    if logo:
        match = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/]+=*)", logo)
        if not match or not base64.b64decode(match[1], validate=True).startswith(b"\x89PNG\r\n\x1a\n"):
            raise ApiError(400, "Choose a PNG school logo.")
    email = field(data, "email", 150, True)
    db.execute("""UPDATE workspace SET name=?, location=?, email=?, phone=?, address=?, academic_year=?,
                  theme=?, logo=?, classes=? WHERE id=1""", (
        field(data, "name", 75), field(data, "location", 100, True),
        email_field(data) if email else "", field(data, "phone", 30, True),
        field(data, "address", 300, True), field(data, "academic_year", 40),
        choice(data, "theme", ("forest", "ocean", "plum")), logo, json.dumps(classes),
    ))


def school_slug(value):
    if not isinstance(value, str) or not SLUG.fullmatch(value) or value == "platform-internal":
        raise ApiError(404, "School workspace not found. Check your school link.")
    return value


def run_api(request, path, data, slug):
    request.cookie_name = "school_session_" + slug.replace("-", "_")
    request.school = slug
    if __package__:
        from .platform_control import school_policy
    else:
        from platform_control import school_policy
    request.policy = school_policy(slug, path)
    try:
        with closing(connect(slug)) as db, db:
            if request.command != "GET":
                if isinstance(db, Postgres):
                    db.execute("SELECT pg_advisory_xact_lock(hashtext(?))", ("school_" + slug.replace("-", "_"),))
                else:
                    db.execute("BEGIN IMMEDIATE")
            return Handler.route(request, db, path, data)
    except MissingWorkspace:
        raise ApiError(404, "School workspace not found. Check your school link.") from None
    except sqlite3.IntegrityError:
        raise ApiError(409, "A record already uses that admission number, roll, email or exam subject.") from None
    except Exception as error:
        if database_url():
            import psycopg

            if isinstance(error, psycopg.IntegrityError):
                raise ApiError(409, "A record already uses that admission number, roll, email or exam subject.") from None
        raise


SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def do_PUT(self):
        self.handle_request()

    def do_DELETE(self):
        self.handle_request()

    def send_payload(self, status, body, content_type, cookie=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, result, cookie=None):
        self.send_payload(status, json.dumps(result).encode(), "application/json; charset=utf-8", cookie)

    def cookie_token(self):
        cookies = SimpleCookie()
        cookies.load(self.headers.get("Cookie", ""))
        item = cookies.get(self.cookie_name)
        return token_hash(item.value) if item else ""

    def static_file(self, path):
        files = {"/": "index.html", "/index.html": "index.html", "/school.css": "school.css",
                 "/school.js": "school.js", "/campus.png": "campus.png", "/icons.js": "icons.js"}
        asset = ROOT / files[path] if path in files else ROOT / "index.html" if re.fullmatch(r"/s/[a-z0-9-]+/?", path) else None
        if not asset or not asset.is_file() or self.command != "GET":
            raise ApiError(404, "Page not found.")
        content_type = mimetypes.guess_type(asset)[0] or "application/octet-stream"
        self.send_payload(200, asset.read_bytes(), content_type)

    def data(self):
        if self.headers.get("X-School-Request") != "1":
            raise ApiError(403, "Invalid request origin.")
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            raise ApiError(403, "Invalid request origin.")
        size = int(self.headers.get("Content-Length", 0))
        if not 0 <= size <= 128000:
            raise ApiError(413, "Request is too large.")
        result = json.loads(self.rfile.read(size)) if size else {}
        if not isinstance(result, dict):
            raise ApiError(400, "Invalid request.")
        return result

    def login(self, db, data):
        email = email_field(data)
        password = data.get("password")
        if not isinstance(password, str) or len(password) > 128:
            raise ApiError(400, "Enter your password.")
        now = int(time.time())
        client = self.client_address[0]
        db.execute("DELETE FROM login_attempts WHERE occurred < ?", (now - 300,))
        attempts = db.execute("SELECT count(*) AS total FROM login_attempts WHERE client=?", (client,)).fetchone()["total"]
        if attempts >= 20:
            raise ApiError(429, "Too many sign-in attempts. Try again in five minutes.")
        account = db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
        salt = account["password"].split(":")[0] if account else "0" * 32
        candidate = password_hash(password, salt)
        if not account or not hmac.compare_digest(candidate, account["password"]):
            db.execute("INSERT INTO login_attempts VALUES(?,?)", (client, now))
            db.commit()
            raise ApiError(401, "Email or password is incorrect.")
        db.execute("DELETE FROM sessions WHERE token=? OR expires<=?", (Handler.cookie_token(self), now))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?,?)", (token_hash(token), account["id"], now + SESSION_AGE))
        return {"user": public_account(account)}, f"{self.cookie_name}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_AGE}"

    def route(self, db, path, data):
        method = self.command
        if (method, path) == ("GET", "/api/config"):
            return {"demo": self.server.demo, "workspace": {**workspace_settings(db), "slug": self.school}, **self.policy}, None
        if (method, path) == ("POST", "/api/login"):
            return Handler.login(self, db, data)
        token = Handler.cookie_token(self)
        user = db.execute("""SELECT a.*,s.expires AS session_expiry FROM accounts a JOIN sessions s ON a.id=s.user_id
                             WHERE s.token=? AND s.expires>?""", (token, int(time.time()))).fetchone()
        if user is None:
            raise ApiError(401, "Please sign in.")
        upgrade(db, self.school, locked=method != "GET")
        if __package__:
            from . import operations, materials
        else:
            import operations, materials
        if (method, path) == ("GET", "/api/live/notifications"):
            if not isinstance(db, Postgres):
                return {"subscription": None}, None
            if __package__:
                from .realtime import notification_subscription
            else:
                from realtime import notification_subscription
            subscription = notification_subscription(db, self.school, user, token, self.policy["modules"])
            return {"subscription": subscription}, None
        expired = f"{self.cookie_name}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
        if (method, path) == ("POST", "/api/logout"):
            db.execute("DELETE FROM sessions WHERE token=?", (token,))
            return {"ok": True}, expired
        if (method, path) == ("GET", "/api/portal"):
            result = portal_data(db, user, self.policy["modules"])
            result["workspace"]["slug"] = self.school
            result.update(operations.portal(db, user, self.policy["modules"]))
            result["materials"] = materials.staff_index(db, user) if self.policy["modules"]["materials"] else []
            result.update(self.policy)
            if not self.policy["modules"]["calendar"] and self.policy["modules"]["attendance"]:
                result["attendance_holidays"] = rows(db, """SELECT start,"end" FROM events WHERE type='Holiday'""")
            for module, collection in (("attendance", "attendance"), ("academics", "marks"),
                                       ("notices", "notices"), ("calendar", "events"),
                                       ("notifications", "notifications")):
                if not self.policy["modules"][module]:
                    result[collection] = []
            result["notifications"] = [
                item for item in result["notifications"] if self.policy["modules"].get(item["page"], True)
            ]
            return result, None
        if method == "GET" and (match := re.fullmatch(r"/api/attendance/audit/(\d{4}-\d{2}-\d{2})", path)):
            require(user, *LEADERS)
            day = date_field({"day": match[1]}, "day")
            return {"changes": rows(db, """SELECT c.student_id,c.previous_status,c.status,c.changed_at,
                          a.name AS actor,s.name AS student FROM attendance_changes c
                          JOIN accounts a ON a.id=c.actor_id JOIN students s ON s.id=c.student_id
                          WHERE c.day=? ORDER BY c.changed_at DESC LIMIT 200""", (day,))}, None
        if method == "GET" and (match := re.fullmatch(r"/api/materials/(\d+)/reports", path)):
            return {"reports": materials.reports(db, user, int(match[1]))}, None
        if (method, path) == ("POST", "/api/password"):
            change_password(db, user, data, True)
            return {"ok": True}, expired
        if (method, path) == ("PUT", "/api/workspace"):
            save_workspace(db, user, data)
        elif (method, path) == ("POST", "/api/attendance"):
            save_attendance(db, user, data)
        elif (method, path) == ("POST", "/api/accounts"):
            save_account(db, user, data)
        elif (method, path) == ("POST", "/api/admissions"):
            operations.apply(db, user, data)
        elif method == "POST" and (match := re.fullmatch(r"/api/admissions/(\d+)/decision", path)):
            operations.decide(db, user, data, int(match[1]))
        elif (method, path) == ("POST", "/api/fees"):
            operations.charge(db, user, data)
        elif method == "POST" and (match := re.fullmatch(r"/api/fees/(\d+)/payments", path)):
            operations.pay(db, user, data, int(match[1]))
        elif method == "POST" and (match := re.fullmatch(r"/api/materials/(\d+)/unpublish", path)):
            materials.unpublish(db, user, int(match[1]))
        elif match := re.fullmatch(r"/api/materials(?:/(\d+))?", path):
            record = int(match[1]) if match[1] else None
            if (method == "POST" and record is None) or (method == "PUT" and record is not None):
                materials.save(db, user, data, record)
            elif method == "DELETE" and record is not None:
                materials.delete(db, user, record)
            else:
                raise ApiError(405, "Method not allowed.")
        elif method == "PUT" and (match := re.fullmatch(r"/api/accounts/(\d+)/children", path)):
            require(user, "admin")
            record = int(match[1])
            if not db.execute("SELECT 1 FROM accounts WHERE id=? AND role='parent'", (record,)).fetchone():
                raise ApiError(404, "Parent account not found.")
            set_parent_links(db, record, parent_links(db, user, data))
        elif method == "POST" and (match := re.fullmatch(r"/api/accounts/(\d+)/password", path)):
            require(user, "admin")
            account = db.execute("SELECT * FROM accounts WHERE id=? AND role!='admin'",
                                 (int(match[1]),)).fetchone()
            if account is None:
                raise ApiError(404, "Account not found.")
            change_password(db, account, data, False)
        elif (method, path) == ("POST", "/api/notifications/read"):
            visible = visible_notifications(db, user)
            selected = data.get("id")
            db.executemany("INSERT INTO notification_reads VALUES(?,?) ON CONFLICT DO NOTHING", [
                (user["id"], item["id"]) for item in visible if selected is None or selected == item["id"]
            ])
        elif match := re.fullmatch(r"/api/(students|marks|notices|events|homework|timetable)(?:/(\d+))?", path):
            table, raw_id = match.groups()
            record = int(raw_id) if raw_id else None
            if (method == "POST" and record is None) or (method == "PUT" and record is not None):
                actions = {"students": save_student, "marks": save_mark, "notices": save_notice, "events": save_event,
                           "homework": operations.save_homework, "timetable": operations.save_period}
                actions[table](db, user, data, record)
            elif method == "DELETE" and record is not None and table in ("notices", "events", "homework", "timetable"):
                require(user, *LEADERS)
                if not db.execute(f"DELETE FROM {table} WHERE id=?", (record,)).rowcount:
                    raise ApiError(404, "Record not found.")
            else:
                raise ApiError(405, "Method not allowed.")
        else:
            raise ApiError(404, "Endpoint not found.")
        return {"ok": True}, None

    def handle_request(self):
        url = urlsplit(self.path)
        path = url.path
        try:
            if not path.startswith("/api/"):
                self.static_file(path)
                return
            data = self.data() if self.command != "GET" else {}
            match = re.fullmatch(r"/api/s/([^/]+)(/.*)", path)
            slug, route = match.groups() if match else (getattr(self.server, "slug", "demo"), path[4:])
            slug = school_slug(slug)
            # Keep the existing API handlers shared between local and Flask requests.
            from types import SimpleNamespace

            context = SimpleNamespace(command=self.command, headers=self.headers, client_address=self.client_address,
                                      server=SimpleNamespace(demo=slug == "demo" and self.server.demo))
            result, cookie = run_api(context, "/api" + route, data, slug)
            self.send_json(200, result, cookie)
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})
        except (ValueError, OverflowError):
            self.send_json(400, {"error": "Invalid request data."})
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    import sys

    sys.modules["server"] = sys.modules[__name__]
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--create-school", metavar="SLUG")
    parser.add_argument("--name", default="Cedar Grove School")
    options = parser.parse_args()
    if options.demo and options.create_school:
        parser.error("Choose --demo or --create-school.")
    slug = school_slug(options.create_school or ("demo" if options.demo else "cedar-grove"))
    if options.create_school and slug == "demo":
        parser.error("The demo name is reserved.")
    initialize(options.demo, slug, options.name)
    if options.create_school:
        print(f"School workspace ready at /s/{slug}")
        raise SystemExit()
    with ThreadingHTTPServer(("127.0.0.1", options.port), Handler) as server:
        server.demo = options.demo
        server.slug = slug
        print(f"School portal: http://127.0.0.1:{options.port}/", flush=True)
        server.serve_forever()
