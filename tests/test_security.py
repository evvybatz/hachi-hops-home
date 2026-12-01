"""Security test suite for "Hachi Hops Home!".

Run from the platform-game folder:

    python -m pytest tests -v

The tests use Flask's built-in test client, so no server needs to be running.
They cover: input validation, game-state authority, error handling, browser
output and production configuration. See the notes in each section for what a
failing test means.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as game_app          # noqa: E402
from game import CONFIG, LEVELS  # noqa: E402

JS_DIR = ROOT / "static" / "js"
LEAK_MARKERS = [
    "Traceback", "Werkzeug", "Python/", "File \"", "/home/", "C:\\", ".py",
    "flask", "jinja", "debugger", "__debugger__", "secret internal detail",
]


@pytest.fixture(scope="module")
def client():
    game_app.app.config["TESTING"] = False      # behave like production (no exception propagation)
    return game_app.app.test_client()


@pytest.fixture(scope="module")
def boom_client():
    """A client for a copy of the app with one route that always crashes."""
    import importlib
    mod = importlib.reload(game_app)

    def boom():
        raise RuntimeError("secret internal detail: /srv/app/app.py password=hunter2")

    mod.app.add_url_rule("/__test_boom", "test_boom", boom)
    return mod.app.test_client()


def assert_no_leak(resp):
    text = resp.get_data(as_text=True)
    headers = "\n".join(f"{k}: {v}" for k, v in resp.headers)
    for marker in LEAK_MARKERS:
        assert marker not in text, f"response body leaks {marker!r}"
    assert "Werkzeug" not in headers and "Python/" not in headers, "Server header leaks versions"


# ---------------------------------------------------------------------------
# 1. INPUT VALIDATION  (the only client-controlled input is the URL, esp. /api/levels/<n>)
# ---------------------------------------------------------------------------

class TestInputValidation:
    @pytest.mark.parametrize("n", range(1, len(LEVELS) + 1))
    def test_valid_level_numbers(self, client, n):
        r = client.get(f"/api/levels/{n}")
        assert r.status_code == 200
        assert r.is_json and r.get_json()["number"] == n

    def test_missing_input(self, client):
        assert client.get("/api/levels/").status_code in (200, 308, 404)   # list or redirect, never a crash
        r = client.get("/api/levels//")
        assert r.status_code == 404

    @pytest.mark.parametrize("bad", [
        "", "abc", "1.5", "1e3", "true", "null", "None", "NaN", "0x1",
        "1'%20OR%20'1'='1", "1;DROP%20TABLE%20levels", "%3Cscript%3Ealert(1)%3C/script%3E",
        "%00", "1%00", "%ff%fe", "%E2%98%83", "../1", "..%2f1", "1/../2",
    ])
    def test_incorrect_types_and_unexpected_values(self, client, bad):
        r = client.get(f"/api/levels/{bad}")
        assert r.status_code in (404, 400, 308), f"{bad!r} -> {r.status_code}"
        assert r.status_code < 500
        assert_no_leak(r)

    @pytest.mark.parametrize("n", ["0", "-1", "-999999", "-0", str(len(LEVELS) + 1)])
    def test_out_of_range_and_negative_values(self, client, n):
        r = client.get(f"/api/levels/{n}")
        assert r.status_code == 404
        assert r.get_json() == {"error": "Not found."}

    @pytest.mark.parametrize("n", [str(2 ** 31), str(2 ** 63), str(2 ** 64), "9" * 5000, "9" * 100000])
    def test_extremely_large_values(self, client, n):
        r = client.get(f"/api/levels/{n}")
        assert r.status_code in (404, 414)         # never 500, never a hang
        assert_no_leak(r)

    def test_very_long_path_and_query(self, client):
        assert client.get("/" + "a" * 20000).status_code == 404
        assert client.get("/api/config?" + "x=1&" * 5000).status_code == 200

    def test_query_parameters_cannot_change_behaviour(self, client):
        base = client.get("/api/levels/1").get_json()
        for qs in ("?number=3", "?level=4", "?score=5000000", "?debug=1", "?lives=99"):
            assert client.get("/api/levels/1" + qs).get_json() == base

    @pytest.mark.parametrize("path", [
        "/static/../app.py", "/static/%2e%2e/app.py", "/static/..%2fapp.py",
        "/static/....//app.py", "/static/..%5capp.py", "/static//etc/passwd",
        "/static/%00", "/.git/config", "/requirements.txt", "/app.py",
    ])
    def test_path_traversal_and_source_disclosure(self, client, path):
        r = client.get(path, follow_redirects=True)   # "//" is merged by Flask via a redirect
        assert r.status_code == 404
        body = r.get_data(as_text=True)
        assert "Flask(" not in body and "[core]" not in body and "root:" not in body

    def test_sprite_listing_only_returns_safe_image_names(self, client):
        data = client.get("/api/sprites").get_json()
        assert set(data) == {"hachi", "nana"}
        for names in data.values():
            for name in names:
                assert re.fullmatch(r"[\w .\-]+\.(png|webp|gif)", name, re.I), name
                assert "/" not in name and "\\" not in name and ".." not in name


# ---------------------------------------------------------------------------
# 2. GAME STATE  (the server holds no player state; the browser is authoritative)
# ---------------------------------------------------------------------------

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class TestGameStateAuthority:
    def test_no_route_accepts_state_changing_methods(self):
        """No endpoint can receive a score, level, lives or win claim."""
        for rule in game_app.app.url_map.iter_rules():
            assert set(rule.methods) <= SAFE_METHODS, f"{rule.rule} allows {rule.methods}"

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    @pytest.mark.parametrize("path", [
        "/", "/api/config", "/api/levels", "/api/levels/1", "/api/story", "/api/sprites",
    ])
    def test_forged_state_updates_are_rejected(self, client, method, path):
        body = {"score": 5000000, "level": 3, "lives": 99, "won": True}
        r = getattr(client, method)(path, json=body)
        assert r.status_code == 405
        assert_no_leak(r)

    @pytest.mark.parametrize("path", ["/api/score", "/api/progress", "/api/win", "/api/save",
                                      "/api/lives", "/api/submit", "/admin", "/debug", "/console"])
    def test_no_hidden_state_or_admin_endpoints(self, client, path):
        for method in ("get", "post"):
            assert getattr(client, method)(path, json={"score": 5000000}).status_code in (404, 405)

    def test_server_sets_no_cookies_or_sessions(self, client):
        for path in ("/", "/api/levels/1"):
            assert "Set-Cookie" not in client.get(path).headers
        assert not game_app.app.config.get("SECRET_KEY")

    def test_any_level_is_readable_so_levels_are_not_secret(self, client):
        """DOCUMENTED LIMITATION: level 4 can be requested without playing 1-3.
        That is acceptable because levels are public game data, not a reward."""
        assert client.get(f"/api/levels/{len(LEVELS)}").status_code == 200

    def test_browser_never_sends_state_to_server(self):
        """The JS must not POST scores/levels; if it did, the server would need to validate them."""
        for js in JS_DIR.glob("*.js"):
            text = js.read_text(encoding="utf-8")
            assert not re.search(r"method\s*:\s*[\"'](POST|PUT|PATCH|DELETE)", text, re.I), js.name
            assert "XMLHttpRequest" not in text and "sendBeacon" not in text and "WebSocket" not in text, js.name

    def test_level_data_supports_legitimate_win_conditions(self):
        """Server-side data sanity: every level can actually be finished."""
        numbers = [lv["number"] for lv in LEVELS]
        assert numbers == list(range(1, len(LEVELS) + 1)), "levels must be sequential"
        for lv in LEVELS:
            g, s = lv["goal"], lv["spawn"]
            assert 0 <= g["x"] and g["x"] + g["w"] <= lv["worldWidth"], f"level {lv['number']} goal outside world"
            assert 0 <= s["x"] < lv["worldWidth"]
            assert 0 <= lv["itemsRequired"] <= len(lv["collectibles"]), f"level {lv['number']}: not enough items to win"
            assert lv["timeLimit"] is None or lv["timeLimit"] > 0

    def test_lives_and_scoring_config_are_sane(self):
        assert CONFIG["player"]["startingLives"] >= 1
        assert CONFIG["player"]["startingLives"] <= 10


# ---------------------------------------------------------------------------
# 3. ERROR HANDLING
# ---------------------------------------------------------------------------

class TestErrorHandling:
    def test_unhandled_exception_returns_generic_500(self, boom_client):
        r = boom_client.get("/__test_boom")
        assert r.status_code == 500
        assert "Something went wrong" in r.get_data(as_text=True)
        assert "hunter2" not in r.get_data(as_text=True)
        assert_no_leak(r)

    def test_app_keeps_working_after_errors(self, boom_client):
        for _ in range(3):
            assert boom_client.get("/__test_boom").status_code == 500
        assert boom_client.get("/api/levels/1").status_code == 200

    def test_404_is_generic_html_for_pages_and_json_for_api(self, client):
        page = client.get("/nope")
        assert page.status_code == 404 and "text/html" in page.content_type
        assert_no_leak(page)
        api = client.get("/api/nope")
        assert api.status_code == 404 and api.get_json() == {"error": "Not found."}

    @pytest.mark.parametrize("method", ["post", "put", "delete", "patch"])
    def test_405_is_generic(self, client, method):
        r = getattr(client, method)("/api/config")
        assert r.status_code == 405
        assert r.get_json() == {"error": "Method not allowed."}

    def test_malformed_requests_do_not_crash(self, client):
        r = client.post("/api/levels/1", data=b"\xff\xfe\x00not json", content_type="application/json")
        assert r.status_code == 405
        r = client.get("/api/levels/1", headers={"Content-Type": "application/json", "X-Forwarded-For": "' OR 1=1 --"})
        assert r.status_code == 200
        r = client.open("/api/levels/1", method="TRACE")
        assert r.status_code in (405, 501)

    def test_error_pages_do_not_reflect_user_input(self, client):
        r = client.get("/<script>alert(1)</script>")
        body = r.get_data(as_text=True)
        assert "<script>" not in body and "alert(1)" not in body

    def test_errors_use_correct_status_codes(self, client):
        assert client.get("/api/levels/999").status_code == 404
        assert client.post("/").status_code == 405
        assert client.get("/api/levels/1").status_code == 200


# ---------------------------------------------------------------------------
# 4. BROWSER OUTPUT  (untrusted data must be displayed safely)
# ---------------------------------------------------------------------------

class TestBrowserOutput:
    def test_template_autoescapes_the_title(self):
        with game_app.app.test_request_context("/"):
            html = game_app.render_template("index.html", title="<script>alert(1)</script>\"'><img src=x onerror=alert(2)>")
        assert "<script>alert(1)</script>" not in html
        assert "<img src=x" not in html
        assert "&lt;script&gt;" in html

    def test_no_dangerous_sinks_in_client_code(self):
        """Static check: nothing in the JS turns data into HTML or code."""
        sinks = re.compile(
            r"\.innerHTML|\.outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function|"
            r"setTimeout\(\s*[\"'`]|setInterval\(\s*[\"'`]|createContextualFragment|\.srcdoc|javascript:"
        )
        hits = [f"{p.name}:{i}" for p in JS_DIR.glob("*.js")
                for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if sinks.search(line)]
        assert not hits, f"dangerous sinks found: {hits}"

    def test_inline_script_and_event_handlers_absent_from_page(self, client):
        html = client.get("/").get_data(as_text=True)
        assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, re.I), "inline <script> found"
        assert not re.search(r"\son\w+\s*=", html, re.I), "inline event handler found"

    def test_json_endpoints_are_not_served_as_html(self, client):
        for path in ("/api/config", "/api/levels", "/api/levels/1", "/api/story", "/api/sprites"):
            r = client.get(path)
            assert r.content_type.startswith("application/json"), path
            assert r.headers["X-Content-Type-Options"] == "nosniff"

    def test_story_text_contains_no_markup(self):
        """Story/level text is drawn on a canvas, but keep the data free of HTML anyway."""
        from game import STORY
        def walk(x):
            if isinstance(x, str):
                yield x
            elif isinstance(x, dict):
                for v in x.values():
                    yield from walk(v)
            elif isinstance(x, list):
                for v in x:
                    yield from walk(v)
        for text in list(walk(STORY)) + list(walk(LEVELS)):
            assert "<" not in text and ">" not in text, text


# ---------------------------------------------------------------------------
# 5. CONFIGURATION  (production-oriented settings)
# ---------------------------------------------------------------------------

class TestConfiguration:
    def test_debug_is_off_by_default(self):
        assert game_app.app.debug is False
        assert game_app.DEBUG is False

    def test_debug_is_opt_in_only(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import app; print(app.app.debug)")
        env_off = {k: v for k, v in os.environ.items() if k != "HACHI_DEBUG"}
        off = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True, env=env_off)
        on = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT)], capture_output=True, text=True,
                            env={**env_off, "HACHI_DEBUG": "1"})
        assert off.stdout.strip() == "False" and on.stdout.strip() == "True"

    def test_source_does_not_hardcode_debug_true(self):
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        assert not re.search(r"debug\s*=\s*True", src)
        assert 'host="127.0.0.1"' in src or "host='127.0.0.1'" in src

    def test_security_headers_present(self, client):
        for path in ("/", "/api/config", "/nope"):
            h = client.get(path).headers
            assert h["X-Content-Type-Options"] == "nosniff"
            assert h["X-Frame-Options"] == "DENY"
            assert h["Referrer-Policy"] == "no-referrer"
            assert "Content-Security-Policy" in h

    def test_csp_is_strict(self, client):
        csp = client.get("/").headers["Content-Security-Policy"]
        assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp
        assert "default-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "object-src 'none'" in csp
        assert not re.search(r"script-src[^;]*(\*|http:)", csp)

    def test_development_endpoints_are_absent(self, client):
        for path in ("/console", "/?__debugger__=yes&cmd=resource&f=style.css", "/?__debugger__=yes&cmd=printpin"):
            body = client.get(path).get_data(as_text=True)
            assert "Werkzeug Debugger" not in body and "Console" not in body[:300]

    def test_no_secrets_in_source(self):
        pattern = re.compile(r"(api[_-]?key|secret[_-]?key|passw(or)?d|token|BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16})\s*[=:]\s*[\"'][^\"']{6,}", re.I)
        for path in list(ROOT.glob("*.py")) + list((ROOT / "game").glob("*.py")) + list(JS_DIR.glob("*.js")):
            assert not pattern.search(path.read_text(encoding="utf-8")), path.name

    def test_gitignore_exists_to_protect_future_secrets(self):
        gi = ROOT / ".gitignore"
        assert gi.exists(), "add a .gitignore covering .env, *.pem, __pycache__/"
        text = gi.read_text()
        assert ".env" in text
