"""Public, school-scoped learning resources, never student records."""

import base64
import binascii
import re
from contextlib import closing
from urllib.parse import urlsplit

if __package__:
    from . import server as s
    from .storage import MissingWorkspace
    from .workspace_schema import has_table
else:
    import server as s
    from storage import MissingWorkspace
    from workspace_schema import has_table

PDF_LIMIT = 2 * 1024 * 1024
MATERIAL_REQUEST_LIMIT = 3 * 1024 * 1024


def staff_index(db, user):
    if user["role"] not in s.ACADEMIC_STAFF:
        return []
    teacher = user["role"] == "teacher"
    return s.rows(db, f"""SELECT id,class,subject,title,body,link,file_name,published,added_on,
                        CASE WHEN ?=1 OR author_id=? THEN 1 ELSE 0 END AS editable,
                        (SELECT COUNT(*) FROM material_reports WHERE material_id=study_materials.id) AS reports
                        FROM study_materials {"WHERE class=?" if teacher else ""}
                        ORDER BY id DESC LIMIT 250""",
                  (0, user["id"], user["scope"]) if teacher else (1, user["id"]))


def save(db, user, data, record):
    s.require(user, *s.ACADEMIC_STAFF)
    existing = record_for_edit(db, user, record) if record else None
    classroom = s.choice(data, "class", s.workspace_settings(db)["classes"])
    if user["role"] == "teacher" and classroom != user["scope"]:
        raise s.ApiError(403, "You can publish material only for your assigned class.")
    body = s.field(data, "body", 12000, True)
    link = s.field(data, "link", 2000, True)
    if link:
        try:
            parsed = urlsplit(link)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or re.search(r"[\s\\\x00-\x1f\x7f]", link)):
                raise ValueError
        except ValueError:
            raise s.ApiError(400, "Use a complete HTTPS resource link.") from None
    attachment = data.get("pdf", "")
    remove = data.get("remove_pdf") == "yes"
    filename = "" if remove else (existing["file_name"] if existing else "")
    values = {}
    if attachment:
        if not isinstance(attachment, str) or len(attachment) > 4 * ((PDF_LIMIT + 2) // 3):
            raise s.ApiError(413, "Choose a PDF no larger than 2 MB.")
        try:
            raw = base64.b64decode(attachment, validate=True)
        except (ValueError, binascii.Error):
            raise s.ApiError(400, "Invalid PDF upload.") from None
        if len(raw) > PDF_LIMIT:
            raise s.ApiError(413, "Choose a PDF no larger than 2 MB.")
        if not re.match(rb"%PDF-[12]\.[0-9]", raw) or b"%%EOF" not in raw[-2048:]:
            raise s.ApiError(400, "Choose a valid PDF file.")
        filename = s.field(data, "file_name", 100)
        filename = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip(". ")
        if not filename.lower().endswith(".pdf"):
            filename = "study-material.pdf"
        values["pdf"] = raw
    elif remove:
        values["pdf"] = None
    if not (body or link or filename):
        raise s.ApiError(400, "Add notes, an HTTPS link or a PDF.")
    published = int(s.choice(data, "visibility", ("Draft", "Published")) == "Published")
    if published and data.get("confirm_public") != "yes":
        raise s.ApiError(400, "Confirm that this resource can be shared without a password.")
    if not existing:
        values.update(added_on=s.school_day().isoformat(), author_id=user["id"])
    values.update({"class": classroom, "subject": s.field(data, "subject", 80), "title": s.field(data, "title"),
                   "body": body, "link": link, "file_name": filename, "published": published})
    s.save_record(db, "study_materials", record, values)


def record_for_edit(db, user, record):
    s.require(user, *s.ACADEMIC_STAFF)
    item = db.execute("SELECT class,author_id,file_name FROM study_materials WHERE id=?", (record,)).fetchone()
    if not item or (user["role"] == "teacher" and (user["scope"], user["id"]) != (item["class"], item["author_id"])):
        raise s.ApiError(404, "Study material not found.")
    return item


def delete(db, user, record):
    record_for_edit(db, user, record)
    db.execute("DELETE FROM study_materials WHERE id=?", (record,))


def unpublish(db, user, record):
    s.require(user, *s.LEADERS)
    if not db.execute("UPDATE study_materials SET published=0 WHERE id=?", (record,)).rowcount:
        raise s.ApiError(404, "Study material not found.")


def reports(db, user, record):
    s.require(user, *s.LEADERS)
    if not db.execute("SELECT 1 FROM study_materials WHERE id=?", (record,)).fetchone():
        raise s.ApiError(404, "Study material not found.")
    return s.rows(db, """SELECT kind,reason,reported_on FROM material_reports
                        WHERE material_id=? ORDER BY reported_on DESC,kind,reason""", (record,))


def policy(slug):
    if __package__:
        from .platform_control import school_policy
    else:
        from platform_control import school_policy
    school_policy(slug, "/api/materials")


def report(slug, record, data):
    policy(slug)
    kind = s.choice(data, "kind", ("Material", "Publisher"))
    reason = s.choice(data, "reason", ("Private information", "Inappropriate content", "Unsafe link", "Other"))
    try:
        with closing(s.connect(slug)) as db, db:
            if not has_table(db, "material_reports"):
                raise s.ApiError(404, "Study material not found.")
            updated = db.execute("""INSERT INTO material_reports(material_id,kind,reason,reported_on)
                SELECT id,?,?,? FROM study_materials WHERE id=? AND published=1
                ON CONFLICT DO NOTHING""", (kind, reason, s.school_day().isoformat(), record))
            if not updated.rowcount and not db.execute(
                "SELECT 1 FROM study_materials WHERE id=? AND published=1", (record,)
            ).fetchone():
                raise s.ApiError(404, "Study material not found.")
    except MissingWorkspace:
        raise s.ApiError(404, "School not found. Check the school link.") from None


def public_data(slug, *, classroom="", subject="", before=None, record=None):
    policy(slug)
    try:
        with closing(s.connect(slug)) as db, db:
            name = s.workspace_settings(db)["name"]
            if not has_table(db, "study_materials"):
                if record:
                    raise s.ApiError(404, "PDF not found.")
                return {"school": name, "materials": [], "subjects": [], "next": None}
            if record:
                item = db.execute("""SELECT pdf,file_name FROM study_materials
                                     WHERE id=? AND published=1 AND pdf IS NOT NULL""", (record,)).fetchone()
                if not item:
                    raise s.ApiError(404, "PDF not found.")
                return bytes(item["pdf"]), item["file_name"]
            filters = s.rows(db, """SELECT DISTINCT class,subject FROM study_materials WHERE published=1
                                    ORDER BY class,subject""")
            clauses, args = ["published=1"], []
            for column, value in (("class", classroom), ("subject", subject)):
                if value:
                    clauses.append(column + "=?")
                    args.append(value)
            if before is not None:
                clauses.append("id<?")
                args.append(before)
            items = s.rows(db, """SELECT id,class,subject,title,body,link,file_name,added_on,author_id AS publisher FROM study_materials
                                 WHERE """ + " AND ".join(clauses) + " ORDER BY id DESC LIMIT 26", args)
            return {"school": name, "materials": items[:25], "subjects": filters,
                    "next": items[24]["id"] if len(items) > 25 else None}
    except MissingWorkspace:
        raise s.ApiError(404, "School not found. Check the school link.") from None
