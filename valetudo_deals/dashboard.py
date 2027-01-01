"""Small Supervisor-ingress dashboard; standard library, no external HTTP exposure."""
import copy
import hmac
import json
import logging
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import watcher

LOG = logging.getLogger(__name__)
HERE = Path(__file__).parent
VERSION = "0.4.0"
INGRESS_PEER = "172.30.32.2"


def read_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def atomic_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False))
    tmp.replace(path)


class Dashboard:
    def __init__(self, path, cfg, interval, dry_run):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.base = copy.deepcopy(cfg)
        self.interval = interval
        self.dry_run = dry_run
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.token = secrets.token_urlsafe(32)
        self.settings_path = self.path / "dashboard_prices.json"
        self.history_path = self.path / "dashboard_deals.json"
        self.words_path = self.path / "dashboard_words.json"
        try:
            self.blocked_words = watcher.normalized_blocked_words(read_json(self.words_path, []))
        except ValueError:
            LOG.warning("Invalid stored blocked words; using defaults.")
            self.blocked_words = []
        saved = read_json(self.settings_path, {})
        self.overrides = saved if isinstance(saved, dict) else {}
        saved_history = read_json(self.history_path, [])
        self.history = [r for r in saved_history if isinstance(r, dict)][:200] if isinstance(saved_history, list) else []
        self.revision = 0
        self.status = {"scanning": False, "last_scan": None, "next_scan": None,
                       "last_count": 0, "last_error": None, "vision": "Not started"}
        self.last_manual = -float("inf")

    def effective(self):
        with self.lock:
            cfg = copy.deepcopy(self.base)
            cfg["blocked_words"] = list(self.blocked_words)
            for model in cfg["models"]:
                model["enabled"] = True
                entry = self.overrides.get(model["name"])
                if self.valid_entry(entry):
                    model.update(entry)
            return cfg

    @staticmethod
    def valid_entry(entry):
        return (isinstance(entry, dict) and set(entry) == {"max_price", "enabled", "exceptional_only"}
                and type(entry["max_price"]) is int and 0 <= entry["max_price"] <= 10000
                and type(entry["enabled"]) is bool and type(entry["exceptional_only"]) is bool)

    def update_prices(self, payload):
        if not isinstance(payload, dict) or type(payload.get("revision")) is not int:
            raise ValueError("Invalid price update")
        rows = payload.get("models")
        names = {m["name"] for m in self.base["models"]}
        if not isinstance(rows, list) or not 1 <= len(rows) <= len(names):
            raise ValueError("Invalid model list")
        updates = {}
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"name", "max_price", "enabled", "exceptional_only"}:
                raise ValueError("Invalid model settings")
            name = row["name"]
            if not isinstance(name, str) or name not in names or name in updates:
                raise ValueError("Invalid or duplicate model")
            entry = {k: v for k, v in row.items() if k != "name"}
            if not self.valid_entry(entry):
                raise ValueError("Price must be an integer from 0 to 10000; switches must be boolean")
            updates[name] = entry
        with self.lock:
            if payload["revision"] != self.revision:
                raise Conflict("Prices changed in another session. Refresh and retry.")
            merged = dict(self.overrides, **updates)
            atomic_json(self.settings_path, merged)
            self.overrides = merged
            self.revision += 1
        return self.snapshot()

    def reset_prices(self, payload):
        with self.lock:
            if not isinstance(payload, dict) or type(payload.get("revision")) is not int or payload["revision"] != self.revision:
                raise Conflict("Prices changed in another session. Refresh and retry.")
            atomic_json(self.settings_path, {})
            self.overrides = {}
            self.revision += 1
        return self.snapshot()

    def update_words(self, payload):
        if not isinstance(payload, dict) or type(payload.get("revision")) is not int:
            raise ValueError("Invalid filter update")
        words = watcher.normalized_blocked_words(payload.get("words"))
        with self.lock:
            if payload["revision"] != self.revision:
                raise Conflict("Settings changed in another session. Refresh and retry.")
            atomic_json(self.words_path, words)
            self.blocked_words = words
            self.revision += 1
        return self.snapshot()

    def request_scan(self):
        with self.lock:
            now = time.monotonic()
            if self.status["scanning"] or self.wake.is_set():
                raise Conflict("A scan is running or already queued.")
            if now - self.last_manual < 60:
                raise Conflict("Please wait one minute between manual scan requests.")
            self.last_manual = now
            self.wake.set()

    def set_status(self, **fields):
        with self.lock:
            self.status.update(fields)

    def record(self, deals, status):
        now = time.time()
        rows = []
        for deal in deals:
            row = {k: deal.get(k) for k in ("id", "model", "title", "price", "location", "url", "note", "limit", "numeric_price")}
            row.update(at=now, delivery=status)
            rows.append(row)
        if not rows:
            return
        with self.lock:
            keys = {(r["id"], r["delivery"]) for r in rows}
            history = (rows + [r for r in self.history if (r.get("id"), r.get("delivery")) not in keys])[:200]
            try:
                atomic_json(self.history_path, history)
            except OSError:
                LOG.warning("Could not save dashboard history.")
            self.history = history

    def snapshot(self):
        with self.lock:
            cfg = self.effective()
            models = [{"name":m["name"], "max_price":m["max_price"], "enabled":m["enabled"],
                       "exceptional_only":m["exceptional_only"], "note":m.get("note", ""),
                       "custom":m["name"] in self.overrides} for m in cfg["models"]]
            return {"version":VERSION, "csrf":self.token, "revision":self.revision,
                    "models":models, "history":copy.deepcopy(self.history),
                    "blocked_words":list(self.blocked_words), "builtin_blocked_words":list(dict.fromkeys(watcher.BUILTIN_BLOCKED_WORDS)),
                    "supported_brands": sorted(set(watcher.SUPPORTED_BRANDS.values())),
                    "status":dict(self.status, pending=self.wake.is_set()), "dry_run":self.dry_run,
                    "interval":self.interval, "image_recognition":self.base["image_recognition"],
                    "alert_unidentified":self.base.get("alert_unidentified",False)}


class Conflict(Exception):
    pass


def make_handler(dashboard, allowed_peer=INGRESS_PEER):
    assets = {"/": ("index.html", "text/html; charset=utf-8"),
              "/index.html": ("index.html", "text/html; charset=utf-8"),
              "/style.css": ("style.css", "text/css; charset=utf-8"),
              "/app.js": ("app.js", "text/javascript; charset=utf-8")}

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, fmt, *args):
            pass  # Avoid access logs that might contain ingress tokens.

        def respond(self, code, body, content_type="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            if self.client_address[0] != allowed_peer:
                self.respond(403, {"error":"Ingress access only."})
                return False
            return True

        def do_GET(self):
            if not self.authorized():
                return
            route = urlsplit(self.path).path
            if route == "/api/state":
                self.respond(200, dashboard.snapshot())
            elif route in assets:
                name, mime = assets[route]
                try:
                    self.respond(200, (HERE / "web" / name).read_bytes(), mime)
                except OSError:
                    self.respond(404, {"error":"File not found"})
            else:
                self.respond(404, {"error":"Not found"})

        def do_POST(self):
            if not self.authorized():
                return
            route = urlsplit(self.path).path
            if route not in ("/api/prices", "/api/prices/reset", "/api/words", "/api/scan"):
                self.respond(404, {"error":"Not found"})
                return
            token = self.headers.get("X-Deal-CSRF", "")
            if not token.isascii() or not hmac.compare_digest(token, dashboard.token):
                self.respond(403, {"error":"Invalid session. Refresh the dashboard."})
                return
            if self.headers.get_content_type() != "application/json":
                self.respond(415, {"error":"JSON required"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 64000:
                    raise ValueError("Invalid request size")
                payload = json.loads(self.rfile.read(size))
                if route == "/api/prices":
                    result = dashboard.update_prices(payload)
                elif route == "/api/prices/reset":
                    result = dashboard.reset_prices(payload)
                elif route == "/api/words":
                    result = dashboard.update_words(payload)
                else:
                    dashboard.request_scan()
                    result = {"queued":True}
                self.respond(200, result)
            except Conflict as exc:
                self.respond(409, {"error":str(exc)})
            except (ValueError, TypeError):
                self.respond(400, {"error":"Invalid settings or request"})
            except OSError:
                self.respond(500, {"error":"Could not save settings"})

    return Handler


def start(dashboard):
    server = ThreadingHTTPServer(("0.0.0.0", 8099), make_handler(dashboard))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="dashboard", daemon=True)
    thread.start()
    return server
