"""Vercel Flask entry point for the CampusDesk school portal."""

import os
from types import SimpleNamespace

from flask import Flask, Response, jsonify, request, send_from_directory
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from school.server import ApiError, ROOT, SECURITY_HEADERS, run_api, school_slug

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 128000
ASSETS = {"school.css", "school.js", "icons.js", "campus.png"}


@app.after_request
def response_headers(response):
    response.headers.update(SECURITY_HEADERS)
    return response


@app.get("/")
@app.get("/s/<slug>")
@app.get("/s/<slug>/")
def index(slug=None):
    return send_from_directory(ROOT, "index.html")


@app.get("/<asset>")
def asset_file(asset):
    if asset in ASSETS:
        return send_from_directory(ROOT, asset, max_age=300)
    return Response(status=404)


@app.route("/api/<path:route>", methods=["GET", "POST", "PUT", "DELETE"])
@app.route("/api/s/<slug>/<path:route>", methods=["GET", "POST", "PUT", "DELETE"])
def api(route, slug=None):
    try:
        slug = school_slug(slug or os.environ.get("SCHOOL_DEFAULT_WORKSPACE", "demo"))
        data = {}
        if request.method != "GET":
            origin = request.headers.get("Origin")
            scheme = "https" if os.environ.get("VERCEL") else request.scheme
            if request.headers.get("X-School-Request") != "1" or (origin and origin != f"{scheme}://{request.host}"):
                raise ApiError(403, "Invalid request origin.")
            data = request.get_json()
            if not isinstance(data, dict):
                raise ApiError(400, "Invalid request.")
        demo = slug == "demo" and os.environ.get("SCHOOL_DEMO") == "1"
        if slug == "demo" and not demo:
            raise ApiError(404, "Open your school's workspace link.")
        read_only = demo and bool(os.environ.get("VERCEL"))
        if read_only and request.method != "GET" and route not in ("login", "logout"):
            raise ApiError(403, "This shared demo is read-only. Use a school workspace to save changes.")
        client = request.headers.get("x-vercel-forwarded-for") if os.environ.get("VERCEL") else request.remote_addr
        context = SimpleNamespace(command=request.method, headers=request.headers,
                                  client_address=(client or "unknown",), server=SimpleNamespace(demo=demo))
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
