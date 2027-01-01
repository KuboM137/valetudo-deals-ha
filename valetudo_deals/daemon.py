"""Supervisor-managed loop: no external Python packages or user tokens."""
import json
import logging
import os
import re
import signal
import threading
import time
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
import watcher

LOG = logging.getLogger("valetudo_deals")
DATA = Path(os.environ.get("VALETUDO_DATA_DIR", "/data"))
MODEL_FILE = Path(__file__).with_name("models.json")
STOP = threading.Event()
SERVICE = re.compile(r"notify\.[a-z0-9_]+")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def load_options(options):
    cfg = json.loads(MODEL_FILE.read_text())
    for key in ("recent_pages", "history_pages", "unknown_model_limit", "include_negotiable_known", "max_messages_per_scan"):
        if key in options:
            cfg[key] = options[key]
    bounds = {"recent_pages": (1, 3), "history_pages": (2, 49), "unknown_model_limit": (0, 1000), "max_messages_per_scan": (1, 10)}
    for key, (lo, hi) in bounds.items():
        val = cfg[key]
        if type(val) is not int or not lo <= val <= hi:
            raise ValueError(f"{key} must be an integer {lo}–{hi}")
    if cfg["history_pages"] < cfg["recent_pages"]:
        raise ValueError("history_pages must be at least recent_pages")
    by_name = {m["name"]: m for m in cfg["models"]}
    for override in options.get("price_overrides", []):
        name = override["model"]
        if name not in by_name:
            raise ValueError(f"Unknown model in price_overrides: {name}")
        ceiling = override["max_price"]
        if type(ceiling) is not int or not 0 <= ceiling <= 10000:
            raise ValueError(f"Invalid price ceiling for {name}")
        by_name[name]["max_price"] = ceiling
        by_name[name]["exceptional_only"] = bool(override.get("exceptional_only", False))
    interval = options.get("scan_interval_minutes", 5)
    if type(interval) is not int or not 5 <= interval <= 1440:
        raise ValueError("Scan interval must be 5–1440 minutes")
    action = options.get("notify_action", "notify.signal_valetudo")
    if not isinstance(action, str) or not SERVICE.fullmatch(action):
        raise ValueError("notify_action must be a legacy notify.* service (e.g. notify.signal_valetudo)")
    for key, default in {
        "image_recognition":True, "recognize_unknown_models":True, "ocr_model_labels":True,
        "alert_unidentified":False,
        "verify_named_models":True, "vision_scan_generic":True,
    }.items():
        value = options.get(key, default)
        if type(value) is not bool:
            raise ValueError(f"{key} must be a boolean")
        cfg[key] = value
    for key, default, lo, hi in [
        ("vision_price_limit",300,0,10000),("vision_listings_per_scan",12,1,20),
        ("vision_photos_per_listing",3,1,8),("vision_similarity_percent",78,50,100),
        ("vision_margin_percent",3,1,20),("vision_cpu_threads",2,1,8),
    ]:
        value=options.get(key,default)
        if type(value) is not int or not lo<=value<=hi:
            raise ValueError(f"{key} out of range")
        cfg[key]=value
    cfg["extra_references"] = options.get("extra_references",[])
    if not isinstance(cfg["extra_references"],list) or len(cfg["extra_references"])>100:
        raise ValueError("extra_references must be a list of up to 100 references")
    if cfg["extra_references"]:
        from vision import allowed,REFERENCE_HOSTS
        for src in cfg["extra_references"]:
            if not isinstance(src.get("model"),str) or not allowed(src.get("url",""),REFERENCE_HOSTS):
                raise ValueError("Invalid extra reference: use an authorized source URL and model name")
    return cfg, interval, action, bool(options.get("dry_run", True))

def notify(action, text):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("SUPERVISOR_TOKEN not present")
    if not SERVICE.fullmatch(action):
        raise ValueError("Invalid notifier")
    url = "http://supervisor/core/api/services/notify/" + action.split(".", 1)[1]
    req = Request(url, method="POST", data=json.dumps({"message": text}, ensure_ascii=False).encode(), headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=20) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError(f"Notification returned HTTP {response.status}")

def acknowledge(st):
    import time
    for deal in st["pending"]:
        key = deal["id"]
        st["notified"][key] = {"numeric_price": deal["numeric_price"], "at": time.time()}
        st["queue"].pop(key, None)
    st["pending"] = []
    st["notified"] = {k:v for k,v in st["notified"].items() if v.get("at", 0) > time.time()-120*86400}
    watcher.save(st)

def cycle(cfg, action, dry_run, dashboard=None):
    st = watcher.read_state()
    batch = watcher.scan(st, cfg)
    if dashboard:
        # A filter edited during an active scan also applies before notification.
        latest = dashboard.effective()
        review = [d for d in batch.get("review", []) if watcher.eligible(d, latest)]
        dashboard.record(review, "review")
        watcher.filter_queued(st, latest)
        batch = watcher.output(st, latest)
    if not batch["count"]:
        LOG.info("No new matching offers.")
        return 0
    if dry_run:
        LOG.info("DRY RUN — %d offer(s):\n%s", batch["count"], batch["message"])
        if dashboard:
            dashboard.record(st["pending"], "preview")
    else:
        try:
            notify(action, batch["message"])
        except Exception:
            if dashboard:
                dashboard.record(st["pending"], "pending")
            raise
        LOG.info("HA accepted notification for %d offer(s).", batch["count"])
        if dashboard:
            dashboard.record(st["pending"], "live")
    acknowledge(st)
    return batch["count"]

def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    DATA.mkdir(parents=True, exist_ok=True)
    options = json.loads((DATA / "options.json").read_text())
    cfg, interval, action, dry_run = load_options(options)
    from dashboard import Dashboard, start
    dashboard = Dashboard(DATA, cfg, interval, dry_run)
    server = start(dashboard)
    # Separate dry-run and live state. Previewing never suppresses future live alerts.
    watcher.STATE = DATA / ("preview_state.json" if dry_run else "state.json")
    if cfg["image_recognition"]:
        try:
            from vision import Vision
            watcher.VISION = Vision(DATA/"vision",cfg)
        except Exception as exc:
            LOG.warning("Vision initialization failed (%s), using text mode.",type(exc).__name__)
    def shutdown(*_):
        STOP.set()
        dashboard.wake.set()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, shutdown)
    LOG.info("Monitoring Slovakia; %d models, interval %d min, dry_run=%s.", len(cfg["models"]), interval, dry_run)
    LOG.info("Sidebar dashboard available through Supervisor ingress.")
    try:
        while not STOP.is_set():
            with dashboard.lock:
                dashboard.wake.clear()
                dashboard.set_status(scanning=True, next_scan=None, last_error=None)
                effective = dashboard.effective()
            if watcher.VISION is not None:
                watcher.VISION.cfg = effective
            count = 0
            error = None
            try:
                count = cycle(effective, action, dry_run, dashboard)
                st = watcher.read_state()
                if st.get("next_scan", 0) > time.time():
                    error = "Bazoš retry backoff active"
            except Exception as exc:
                error = "Scan or notification failed ("+type(exc).__name__+")"
                LOG.error("%s",error)
            if watcher.VISION is not None:
                v = watcher.VISION
                if v.session is not None:
                    vision_status = "CLIP ready" if v.active_refs else f"Indexing references ({len(v.refs)})"
                elif v.model_retry_after > time.time():
                    vision_status = "CLIP retry pending; OCR active"
                else:
                    vision_status = "Waiting for photos"
            else:
                vision_status = "Vision unavailable" if cfg["image_recognition"] else "Off"
            now = time.time()
            dashboard.set_status(scanning=False, last_scan=now, next_scan=now+interval*60,
                                 last_count=count, last_error=error, vision=vision_status)
            dashboard.wake.wait(interval*60)
    finally:
        server.shutdown()
        server.server_close()

if __name__ == "__main__":
    main()
