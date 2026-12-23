"""Vercel Flask entry point for the CampusDesk school portal."""

import os
import re
from io import BytesIO
from types import SimpleNamespace

from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, send_from_directory
from urllib.parse import urlsplit
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from school.server import ApiError, ROOT, SECURITY_HEADERS, integer, run_api, school_slug
from school.materials import MATERIAL_REQUEST_LIMIT, public_data, report
from school.platform_control import MAX_AGE, dispatch
from school.storage import database_url
from school.realtime import subscription_url

app = Flask(__name__, static_folder=None, template_folder=str(ROOT))
app.config["MAX_CONTENT_LENGTH"] = 128000
ASSETS = {"school.css", "school.js", "icons.js", "campus.png", "materials.js", "mobile.js",
          "app-icon.svg", "offline-worker.js", "offline.html"}
PLATFORM_COOKIE = "campusdesk_operator"
REVIEW_ASSETS = ROOT / "review"


def request_data():
    if request.method == "GET":
        return {}
    origin = request.headers.get("Origin")
    scheme = "https" if os.environ.get("VERCEL") else request.scheme
    if request.headers.get("X-School-Request") != "1" or (origin and origin != f"{scheme}://{request.host}"):
        raise ApiError(403, "Invalid request origin.")
    data = request.get_json()
    if not isinstance(data, dict):
        raise ApiError(400, "Invalid request.")
    return data


def client_address():
    if os.environ.get("VERCEL"):
        return request.headers.get("x-vercel-forwarded-for", "unknown")
    return request.remote_addr or "unknown"


def require_deployed_database():
    if os.environ.get("VERCEL") and not database_url():
        raise ApiError(503, "Database setup is pending. Contact your platform administrator.")


@app.after_request
def response_headers(response):
    response.headers.update(SECURITY_HEADERS)
    if url := subscription_url():
        host = urlsplit(url).netloc
        if host.replace(".", "").replace("-", "").replace(":", "").isalnum():
            response.headers["Content-Security-Policy"] += f"; connect-src 'self' wss://{host}"
    return response


@app.get("/")
@app.get("/s/<slug>")
@app.get("/s/<slug>/")
def index(slug=None):
    return send_from_directory(ROOT, "index.html")


@app.get("/app")
def mobile_start():
    return send_from_directory(ROOT, "mobile.html")


@app.get("/app.webmanifest")
def web_manifest():
    return send_from_directory(ROOT, "app.webmanifest", mimetype="application/manifest+json")


@app.get("/privacy")
def privacy():
    email = os.environ.get("CAMPUSDESK_SUPPORT_EMAIL", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email):
        email = ""
    return render_template("privacy.html", support_email=email)


@app.get("/.well-known/assetlinks.json")
def asset_links():
    fingerprints = sorted({value.strip().upper()
        for value in os.environ.get("CAMPUSDESK_ANDROID_FINGERPRINTS", "").split(",")
        if re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2}", value.strip())})
    return jsonify([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": "in.campusdesk.schoolapp",
            "sha256_cert_fingerprints": fingerprints,
        },
    }] if fingerprints else [])


@app.get("/s/<slug>/study")
def study_page(slug):
    response = send_from_directory(ROOT, "materials.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.get("/public/s/<slug>/materials")
@app.get("/public/s/<slug>/materials/<int:record>/pdf")
def public_study(slug, record=None):
    try:
        require_deployed_database()
        slug = school_slug(slug)
        if slug == "demo" and os.environ.get("SCHOOL_DEMO") != "1":
            raise ApiError(404, "Open your school's study link.")
        if record is not None:
            record = integer({"material": record}, "material")
            pdf, name = public_data(slug, record=record)
            response = send_file(BytesIO(pdf), mimetype="application/pdf", download_name=name, as_attachment=True)
        else:
            classroom, subject = request.args.get("class", ""), request.args.get("subject", "")
            if len(classroom) > 24 or len(subject) > 80:
                raise ApiError(400, "Invalid study material filter.")
            before = integer(request.args, "before") if "before" in request.args else None
            response = jsonify(public_data(slug, classroom=classroom, subject=subject, before=before))
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response
    except ApiError as error:
        return jsonify(error=error.message), error.status
    except Exception:
        app.logger.exception("Study library request failed")
        return jsonify(error="Study Material is temporarily unavailable."), 503


@app.post("/public/s/<slug>/materials/<int:record>/report")
def report_material(slug, record):
    try:
        require_deployed_database()
        slug = school_slug(slug)
        if slug == "demo" and os.environ.get("SCHOOL_DEMO") != "1":
            raise ApiError(404, "Open your school's study link.")
        request.max_content_length = 2048
        report(slug, integer({"material": record}, "material"), request_data())
        return jsonify(ok=True)
    except ApiError as error:
        return jsonify(error=error.message), error.status
    except RequestEntityTooLarge:
        return jsonify(error="Request is too large."), 413
    except (ValueError, BadRequest, UnsupportedMediaType):
        return jsonify(error="Invalid report."), 400
    except Exception:
        app.logger.exception("Study material report failed")
        return jsonify(error="Could not send the report."), 503


@app.get("/review")
def review_redirect():
    return redirect("/review/")


@app.get("/review/")
@app.get("/review/<asset>")
def review(asset="index.html"):
    if asset not in {"index.html", "review.css", "review.js"}:
        return Response(status=404)
    response = send_from_directory(REVIEW_ASSETS, asset)
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.get("/admin")
@app.get("/admin/")
def platform_admin():
    return send_from_directory(ROOT, "platform.html")


@app.route("/api/platform/<path:route>", methods=["GET", "POST", "PUT"])
def platform_api(route):
    try:
        require_deployed_database()
        result, token = dispatch(request.method, route, request_data(),
                                 request.cookies.get(PLATFORM_COOKIE, ""), client_address())
        response = jsonify(result)
        if token is not None:
            response.set_cookie(PLATFORM_COOKIE, token, max_age=MAX_AGE if token else 0,
                                secure=request.is_secure or bool(os.environ.get("VERCEL")),
                                httponly=True, samesite="Strict", path="/api/platform")
        return response
    except ApiError as error:
        return jsonify(error=error.message), error.status
    except RequestEntityTooLarge:
        return jsonify(error="Request is too large."), 413
    except (ValueError, OverflowError, BadRequest, UnsupportedMediaType):
        return jsonify(error="Invalid request data."), 400
    except Exception:
        app.logger.exception("Platform request failed")
        return jsonify(error="Platform service is temporarily unavailable."), 503


@app.get("/<asset>")
def asset_file(asset):
    if asset in ASSETS or asset in {"platform.css", "platform.js"}:
        return send_from_directory(ROOT, asset, max_age=300)
    return Response(status=404)


@app.get("/realtime-browser.js")
def realtime_browser():
    return send_from_directory(ROOT.parent / "public", "realtime-browser.js", max_age=300)


@app.route("/api/<path:route>", methods=["GET", "POST", "PUT", "DELETE"])
@app.route("/api/s/<slug>/<path:route>", methods=["GET", "POST", "PUT", "DELETE"])
def api(route, slug=None):
    try:
        slug = school_slug(slug or os.environ.get("SCHOOL_DEFAULT_WORKSPACE", "demo"))
        if request.method in ("POST", "PUT") and (route == "materials" or route.startswith("materials/")):
            request.max_content_length = MATERIAL_REQUEST_LIMIT
        data = request_data()
        demo = slug == "demo" and os.environ.get("SCHOOL_DEMO") == "1"
        read_only = demo and bool(os.environ.get("VERCEL"))
        if read_only and request.method != "GET" and route not in ("login", "logout"):
            raise ApiError(403, "This shared demo is read-only. Use a school workspace to save changes.")
        require_deployed_database()
        if slug == "demo" and not demo:
            raise ApiError(404, "Open your school's workspace link.")
        context = SimpleNamespace(command=request.method, headers=request.headers,
                                  client_address=(client_address(),), server=SimpleNamespace(demo=demo))
        result, cookie = run_api(context, "/api/" + route, data, slug)
        if read_only and route == "config":
            result["read_only"] = True
        response = jsonify(result)
        if cookie:
            if request.is_secure or os.environ.get("VERCEL"):
                cookie += "; Secure"
            response.headers["Set-Cookie"] = cookie
        return response
    except ApiError as error:
        return jsonify(error=error.message), error.status
    except RequestEntityTooLarge:
        return jsonify(error="Request is too large."), 413
    except (ValueError, OverflowError, BadRequest, UnsupportedMediaType):
        return jsonify(error="Invalid request data."), 400
    except Exception:
        app.logger.exception("Portal request failed")
        return jsonify(error="School service is temporarily unavailable."), 503
