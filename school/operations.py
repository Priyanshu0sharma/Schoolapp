"""School office workflows, scoped to the caller's workspace transaction."""

import re

if __package__:
    from . import server as s
else:
    import server as s


def portal(db, user, modules):
    result = {"admissions": [], "fee_charges": [], "fee_payments": [], "homework": [], "timetable": []}
    role = user["role"]
    if modules["admissions"] and role in s.LEADERS:
        result["admissions"] = s.rows(db, "SELECT * FROM admissions ORDER BY applied_on DESC,id DESC")
    if modules["fees"] and role in (*s.FINANCE_STAFF, "parent"):
        where, args = s.student_scope(user)
        charges = f"SELECT id FROM fee_charges WHERE student_id IN (SELECT id FROM students WHERE {where})"
        result["fee_charges"] = s.rows(db, f"""SELECT id,student_id,description,due_on,amount FROM fee_charges
                                             WHERE id IN ({charges}) ORDER BY due_on DESC,id DESC""", args)
        result["fee_payments"] = s.rows(db, f"""SELECT id,charge_id,amount,paid_on,method,reference FROM fee_payments
                                              WHERE charge_id IN ({charges}) ORDER BY paid_on DESC,id DESC""", args)
    where, args = s.student_scope(user)
    if role in s.LEADERS:
        classroom, class_args = "1=1", ()
    elif role == "teacher":
        classroom, class_args = "class=?", (user["scope"],)
    else:
        classroom, class_args = f"class IN (SELECT class FROM students WHERE {where})", args
    if role in (*s.ACADEMIC_STAFF, "parent"):
        if modules["homework"]:
            result["homework"] = s.rows(db, f"""SELECT id,class,subject,title,instructions,assigned_on,due_on,
                CASE WHEN ?=1 OR author_id=? THEN 1 ELSE 0 END AS editable FROM homework
                WHERE {classroom} ORDER BY due_on DESC,id DESC""", (int(role in s.LEADERS), user["id"], *class_args))
        if modules["timetable"]:
            result["timetable"] = s.rows(db, f"SELECT * FROM timetable WHERE {classroom} ORDER BY weekday,start_at,id", class_args)
    return result


def apply(db, user, data):
    s.require(user, *s.LEADERS)
    today = s.school_day().isoformat()
    dob = s.date_field(data, "dob")
    if dob >= today:
        raise s.ApiError(400, "Date of birth must be before today.")
    s.save_record(db, "admissions", None, {
        "name": s.field(data, "name"), "guardian": s.field(data, "guardian"),
        "phone": s.field(data, "phone", 30), "email": s.email_field(data),
        "dob": dob, "class": s.choice(data, "class", s.workspace_settings(db)["classes"]),
        "notes": s.field(data, "notes", 1200, True), "status": "Pending", "applied_on": today,
    })


def decide(db, user, data, record):
    s.require(user, *s.LEADERS)
    entry = db.execute("SELECT * FROM admissions WHERE id=?", (record,)).fetchone()
    if not entry:
        raise s.ApiError(404, "Application not found.")
    if entry["status"] != "Pending":
        raise s.ApiError(409, "This application has already been decided.")
    status = s.choice(data, "status", ("Enrolled", "Declined"))
    student = None
    if status == "Enrolled":
        student = s.save_student(db, user, {**dict(entry), "class": data.get("class"),
            "admission": data.get("admission"), "roll": data.get("roll"),
            "address": data.get("address", ""), "joined": s.school_day().isoformat()}, None)
    db.execute("UPDATE admissions SET status=?,student_id=? WHERE id=?", (status, student, record))


def charge(db, user, data):
    s.require(user, *s.FINANCE_STAFF)
    student = s.accessible_student(db, user, s.integer(data, "student_id"))
    description = s.field(data, "description")
    s.save_record(db, "fee_charges", None, {
        "student_id": student["id"], "description": description, "due_on": s.date_field(data, "due_on"),
        "amount": s.integer(data, "amount", 1, 100000000), "created_by": user["id"],
    })
    s.notify(db, "New fee charge", description, "fees", "parent", student["id"])


def pay(db, user, data, record):
    s.require(user, *s.FINANCE_STAFF)
    charge_row = db.execute("""SELECT c.*, COALESCE((SELECT SUM(p.amount) FROM fee_payments p
                               WHERE p.charge_id=c.id),0) AS paid FROM fee_charges c WHERE id=?""",
                            (record,)).fetchone()
    if not charge_row:
        raise s.ApiError(404, "Fee charge not found.")
    s.accessible_student(db, user, charge_row["student_id"])
    amount = s.integer(data, "amount", 1, 100000000)
    if amount > charge_row["amount"] - charge_row["paid"]:
        raise s.ApiError(409, "Payment exceeds the remaining balance.")
    paid_on = s.date_field(data, "paid_on")
    if paid_on > s.school_day().isoformat():
        raise s.ApiError(400, "Payment date cannot be in the future.")
    method = s.choice(data, "method", ("Cash", "UPI", "Bank transfer", "Cheque"))
    reference = s.field(data, "reference", 100, method == "Cash")
    if reference and db.execute("SELECT 1 FROM fee_payments WHERE charge_id=? AND method=? AND reference=?",
                                (record, method, reference)).fetchone():
        raise s.ApiError(409, "This payment reference has already been recorded for the charge.")
    s.save_record(db, "fee_payments", None, {"charge_id": record, "amount": amount, "paid_on": paid_on,
                                           "method": method, "reference": reference, "received_by": user["id"]})
    s.notify(db, "Fee payment recorded", charge_row["description"], "fees", "parent", charge_row["student_id"])


def save_homework(db, user, data, record):
    s.require(user, *s.ACADEMIC_STAFF)
    classroom = s.choice(data, "class", s.workspace_settings(db)["classes"])
    if user["role"] == "teacher":
        if classroom != user["scope"]:
            raise s.ApiError(403, "You may assign homework only to your class.")
        if record and not db.execute("SELECT 1 FROM homework WHERE id=? AND class=? AND author_id=?",
                                     (record, user["scope"], user["id"])).fetchone():
            raise s.ApiError(404, "Homework not found.")
    today = s.school_day().isoformat()
    due = s.date_field(data, "due_on")
    if not record and due < today:
        raise s.ApiError(400, "Homework cannot be due before it is assigned.")
    values = {"class": classroom, "subject": s.field(data, "subject", 80), "title": s.field(data, "title"),
              "instructions": s.field(data, "instructions", 3000), "due_on": due}
    if record is None:
        values.update(assigned_on=today, author_id=user["id"])
    else:
        existing = db.execute("SELECT assigned_on FROM homework WHERE id=?", (record,)).fetchone()
        if existing and due < existing["assigned_on"]:
            raise s.ApiError(400, "Homework cannot be due before it is assigned.")
    s.save_record(db, "homework", record, values)


def save_period(db, user, data, record):
    s.require(user, *s.LEADERS)
    classroom = s.choice(data, "class", s.workspace_settings(db)["classes"])
    weekday = s.integer(data, "weekday", 1, 7)
    start, end = (s.field(data, key, 5) for key in ("start_at", "end_at"))
    if not all(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) for value in (start, end)) or start >= end:
        raise s.ApiError(400, "Enter valid period times with end after start.")
    if db.execute("""SELECT 1 FROM timetable WHERE class=? AND weekday=? AND start_at<? AND end_at>?
                     AND id<>?""", (classroom, weekday, end, start, record or 0)).fetchone():
        raise s.ApiError(409, "This period overlaps another period for the same class.")
    s.save_record(db, "timetable", record, {"class": classroom, "weekday": weekday, "start_at": start, "end_at": end,
                  "subject": s.field(data, "subject", 80), "teacher": s.field(data, "teacher", 100, True),
                  "room": s.field(data, "room", 80, True)})
