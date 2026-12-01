"""Flask entry point: serves the page and the game data.

Run:   python app.py        then open http://127.0.0.1:5000

Debug mode is OFF by default. For local development only, turn it on with
    set HACHI_DEBUG=1          (Windows)      export HACHI_DEBUG=1   (macOS/Linux)
In production use a real WSGI server (e.g. gunicorn app:app) and leave it off.
"""

import os
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from game import CONFIG, LEVELS, STORY, get_level

app = Flask(__name__)

# Development convenience must not become production configuration: the debugger
# (tracebacks, source code, an interactive console) only runs if explicitly asked for.
DEBUG = os.environ.get("HACHI_DEBUG") == "1"
app.config["DEBUG"] = DEBUG

# Only the files the game itself loads, from the game's own origin
# (plus Google Fonts for the optional Fredoka font).
CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

# Folders for the hand-drawn character sprites, one per character
# (see the README.txt inside each: static/images/hachi, static/images/nana).
SPRITE_ROOT = Path(app.static_folder) / "images"
SPRITE_SETS = ("hachi", "nana")
SPRITE_TYPES = {".png", ".webp", ".gif"}


@app.route("/")
def index():
    return render_template("index.html", title=CONFIG["title"])


@app.route("/api/config")
def api_config():
    """Physics, screen size and key bindings (see game/config.py)."""
    return jsonify(CONFIG)


@app.route("/api/sprites")
def api_sprites():
    """Image files found for each character, e.g. {"hachi": ["idle.png", ...], "nana": []}."""
    found = {}
    for who in SPRITE_SETS:
        folder = SPRITE_ROOT / who
        found[who] = sorted(
            p.name for p in folder.iterdir()
            if p.is_file() and p.suffix.lower() in SPRITE_TYPES
        ) if folder.is_dir() else []
    return jsonify(found)


@app.route("/api/levels")
def api_levels():
    return jsonify(LEVELS)


@app.route("/api/story")
def api_story():
    """The visual-novel scenes shown between levels (see game/story.py)."""
    return jsonify(STORY)


@app.route("/api/levels/<int:number>")
def api_level(number: int):
    level = get_level(number)
    if level is None:
        abort(404)
    return jsonify(level)


# ---- Hardening: headers and error handling -------------------------------------

@app.after_request
def add_security_headers(response):
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _error_response(status: int, message: str):
    """Same short message for everyone: no paths, no source, no framework text."""
    if request.path.startswith("/api/"):
        return jsonify(error=message), status
    body = f"<!doctype html><title>{status}</title><h1>{status}</h1><p>{message}</p>"
    return body, status


@app.errorhandler(HTTPException)
def handle_http_error(err):
    messages = {
        404: "Not found.",
        405: "Method not allowed.",
        400: "Bad request.",
    }
    status = err.code or 500
    resp, code = _error_response(status, messages.get(status, "Something went wrong."))
    return resp, code


@app.errorhandler(Exception)
def handle_unexpected_error(err):
    if app.debug:
        raise err                     # local development: show the real traceback
    # The details go to the server log only, never to the visitor.
    app.logger.error("Unhandled error on %s %s", request.method, request.path, exc_info=err)
    return _error_response(500, "Something went wrong. Please try again later.")


def _quiet_handler():
    """Dev-server request handler that doesn't announce Werkzeug/Python versions.
    (In production, hide the banner in the real server: e.g. nginx `server_tokens off;`.)"""
    from werkzeug.serving import WSGIRequestHandler

    class QuietHandler(WSGIRequestHandler):
        server_version = "hachi"
        sys_version = ""

        def version_string(self):
            return "hachi"

    return QuietHandler


if __name__ == "__main__":
    # Bound to localhost; debug only when HACHI_DEBUG=1 is set explicitly.
    app.run(host="127.0.0.1", port=5000, debug=DEBUG, request_handler=_quiet_handler())
