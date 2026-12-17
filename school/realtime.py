"""Issue a short-lived Neon live-query capability for notification revisions."""

import base64
import hashlib
import json
import os
import re
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def subscription_url():
    url = os.environ.get("NEON_REALTIME_URL", "")
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if (parsed.scheme in ("https", "wss") and parsed.hostname and not parsed.username
            and not parsed.password and not parsed.query and not parsed.fragment):
        return "wss://" + parsed.netloc + parsed.path
    return None


def b64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def seal(secret, database, query, values, session_expiry=None):
    # Neon Realtime's published v2 Compact JWE contract. The browser uses the official SDK.
    if not re.fullmatch(r"nrt_live_1[A-Za-z0-9_-]{43}", secret):
        raise ValueError("Invalid Neon Realtime secret")
    key = base64.urlsafe_b64decode(secret[10:] + "=")
    parameters = [{"type_oid": 0, "value": base64.b64encode(str(value).encode()).decode()} for value in values]
    fingerprint = hashlib.sha256(
        b"neon-live-query-fingerprint-v1\0" + compact({"sql": query, "parameters": parameters})
    ).hexdigest()
    issued = int(time.time())
    expires = min(issued + 60, session_expiry) if session_expiry else issued + 60
    claims = {
        "v": 2, "aud": "realtime-proxy", "database": database, "error_details": "safe",
        "issuer": {"sdk": "javascript", "release_line": "0.2", "query_source": "raw_sql"},
        "query_fingerprint": fingerprint, "sql": query, "parameters": parameters,
        "iat": issued, "exp": expires,
    }
    header = b64url(compact({"alg": "dir", "enc": "A256GCM", "v": 2}))
    iv = os.urandom(12)
    encrypted = AESGCM(key).encrypt(iv, compact(claims), header.encode("ascii"))
    capability = ".".join((header, "", b64url(iv), b64url(encrypted[:-16]), b64url(encrypted[-16:])))
    return {"capability": capability, "queryFingerprint": fingerprint, "expiresAt": expires * 1000}


def notification_subscription(db, slug, user, session_token, modules):
    url = subscription_url()
    secret = os.environ.get("NEON_REALTIME_SECRET")
    if not url or not secret or not modules["notifications"]:
        return None
    # The caller validates the workspace slug and session. This query returns IDs only.
    schema = "school_" + slug.replace("-", "_")
    pages = sorted(page for page, enabled in modules.items() if enabled)
    placeholders = ", ".join(f"${index}::text" for index in range(3, len(pages) + 3))
    query = f"""SELECT n.id FROM "{schema}".notifications n
        JOIN "{schema}".accounts a ON a.id = $1::integer
        WHERE (n.audience = 'all' OR n.audience = a.role
               OR (n.audience='teacher' AND a.role IN ('principal','vice_principal')))
          AND (n.student_id IS NULL OR EXISTS (
            SELECT 1 FROM "{schema}".parent_students p WHERE p.account_id=a.id AND p.student_id=n.student_id
          ))
          AND n.page IN ({placeholders})
          AND EXISTS (SELECT 1 FROM "{schema}".sessions s WHERE s.user_id = a.id AND s.token = $2::text)
        ORDER BY n.id DESC LIMIT 1"""
    database = db.execute("SELECT current_database() AS name").fetchone()["name"]
    sealed = seal(secret, database, query, [user["id"], session_token, *pages], user["session_expiry"])
    return {"url": url, "query": sealed}
