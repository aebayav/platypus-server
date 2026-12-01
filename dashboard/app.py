"""Flask app serving the Platypus dashboard and its REST API."""

import argparse
import hmac
import os
import socket
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, redirect, request, send_from_directory, session, url_for

from . import compose, dockerctl, firewall, metrics, prometheus, systemd
from . import __version__ as _DASHBOARD_VERSION
from .auth import (
    check_credentials,
    clear_login_failures,
    ensure_csrf_token,
    get_secret_key,
    has_configured_credentials,
    is_authenticated,
    is_rate_limited,
    login_required,
    provision_runtime_password,
    record_login_failure,
    using_default_credentials,
)
from .services import get_services

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.secret_key = get_secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

# Record the start time for the /health uptime field.
_APP_START: float = time.monotonic()
_APP_START_UTC: datetime = datetime.now(timezone.utc)
_PLATYPUS_RUNTIME_DIR: Path = Path("/opt/platypus")

CHECK_TIMEOUT = 1.5

# ---------------------------------------------------------------------------
# Background metrics recorder
# ---------------------------------------------------------------------------

def _start_metrics_recorder() -> None:
    """Record CPU + memory into the history ringbuffer every 3 seconds."""
    def _loop() -> None:
        while True:
            try:
                m = metrics.get_metrics()
                metrics.history.record(
                    m["cpu_percent"],
                    m["memory"]["percent"],
                )
            except Exception:  # noqa: BLE001
                pass
            time.sleep(3)

    t = threading.Thread(target=_loop, daemon=True, name="metrics-recorder")
    t.start()


_start_metrics_recorder()

# ---------------------------------------------------------------------------
# Service health helpers
# ---------------------------------------------------------------------------

def _http_check(url: str) -> int | None:
    try:
        with urllib.request.urlopen(url, timeout=CHECK_TIMEOUT) as resp:
            return resp.status
    except Exception:  # noqa: BLE001
        return None


def _tcp_check(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=CHECK_TIMEOUT):
            return True
    except OSError:
        return False


def _check_service(svc: dict) -> dict:
    if "url" in svc:
        code = _http_check(svc["url"])
        return {
            "name": svc["name"],
            "url": svc["url"],
            "status": "up" if code is not None else "down",
            "http_code": code,
        }
    host = svc.get("host", "localhost")
    port = svc.get("port")
    up = port is not None and _tcp_check(host, port)
    return {
        "name": svc["name"],
        "url": f"{host}:{port}" if port is not None else host,
        "status": "up" if up else ("down" if port is not None else "unknown"),
    }


def _snapshot() -> dict:
    items = get_services()
    with ThreadPoolExecutor(max_workers=len(items) or 1) as pool:
        services = list(pool.map(_check_service, items))
    return {"metrics": metrics.get_metrics(), "services": services}

# ---------------------------------------------------------------------------
# Public health endpoint — no auth required (for monitoring tools)
# ---------------------------------------------------------------------------


@app.get("/health")
def health():
    """Lightweight health check used by Uptime Kuma, Prometheus, etc.

    Always returns HTTP 200.  The ``status`` field signals application health:
    - ``"ok"``       — everything is within normal thresholds
    - ``"degraded"`` — CPU > 95 % or disk > 90 %
    """
    try:
        m = metrics.get_metrics()
        cpu: float = m.get("cpu_percent", 0.0)
        mem: float = m.get("memory", {}).get("percent", 0.0)
        disk: float = m.get("disk", {}).get("percent", 0.0)
    except Exception:  # noqa: BLE001
        cpu = mem = disk = 0.0

    degraded = cpu > 95.0 or disk > 90.0
    uptime_seconds = round(time.monotonic() - _APP_START)

    return jsonify(
        {
            "status": "degraded" if degraded else "ok",
            "version": _DASHBOARD_VERSION,
            "uptime_seconds": uptime_seconds,
            "started_at": _APP_START_UTC.isoformat(),
            "checks": {
                "cpu_percent": round(cpu, 1),
                "memory_percent": round(mem, 1),
                "disk_percent": round(disk, 1),
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


@app.get("/metrics")
def metrics_endpoint():
    """Prometheus text exposition endpoint (loopback, session-authed, or Bearer token)."""
    expected_token = os.environ.get("DASHBOARD_METRICS_TOKEN", "").strip()
    if expected_token:
        auth_header = request.headers.get("Authorization") or ""
        provided = (
            auth_header[7:].strip()
            if auth_header.lower().startswith("bearer ")
            else ""
        )
        if not provided or not hmac.compare_digest(
            provided.encode("utf-8"),
            expected_token.encode("utf-8"),
        ):
            return jsonify({"error": "unauthorized"}), 401
    else:
        remote = (request.remote_addr or "").strip()
        if remote not in ("127.0.0.1", "::1", "localhost") and not is_authenticated():
            return jsonify({"error": "unauthorized"}), 401

    body = prometheus.render_prometheus_metrics(
        snapshot=_snapshot(),
        uptime_seconds=time.monotonic() - _APP_START,
        platypus_dir=_PLATYPUS_RUNTIME_DIR,
    )
    return Response(body, mimetype="text/plain", headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"})


# ---------------------------------------------------------------------------
# Auth routes (public)
# ---------------------------------------------------------------------------

@app.get("/login")
def login_page():
    if is_authenticated():
        return redirect(url_for("index"))
    return send_from_directory(app.static_folder, "login.html")


@app.post("/api/login")
def api_login():
    client_ip = request.remote_addr or "unknown"
    if is_rate_limited(client_ip):
        return jsonify({"error": "Too many login attempts. Try again later."}), 429

    data = request.get_json(silent=True) or {}
    if check_credentials(
        (data.get("username") or "").strip(),
        (data.get("password") or ""),
    ):
        clear_login_failures(client_ip)
        session["authenticated"] = True
        csrf_token = ensure_csrf_token()
        resp = jsonify({"ok": True, "csrf_token": csrf_token})
        resp.set_cookie("platypus_csrf", csrf_token, httponly=False, samesite="Lax")
        return resp

    record_login_failure(client_ip)
    return jsonify({"error": "Invalid credentials"}), 401


@app.get("/api/logout")
@app.post("/api/logout")
def api_logout():
    session.clear()
    resp = redirect(url_for("login_page"))
    resp.delete_cookie("platypus_csrf")
    return resp


@app.get("/api/auth/info")
def api_auth_info():
    """Public endpoint — reports credential configuration state."""
    payload: dict = {
        "default_credentials": using_default_credentials(),
        "credentials_configured": has_configured_credentials(),
    }
    if is_authenticated():
        payload["csrf_token"] = ensure_csrf_token()
    return jsonify(payload)

# ---------------------------------------------------------------------------
# Main page
# ---------------------------------------------------------------------------

@app.get("/")
@login_required
def index():
    csrf_token = ensure_csrf_token()
    resp = send_from_directory(app.static_folder, "index.html")
    resp.set_cookie("platypus_csrf", csrf_token, httponly=False, samesite="Lax")
    return resp

# ---------------------------------------------------------------------------
# System metrics
# ---------------------------------------------------------------------------

@app.get("/api/status")
@login_required
def status():
    return jsonify(_snapshot())


@app.get("/api/metrics/history")
@login_required
def api_metrics_history():
    points = request.args.get("points", 200, type=int)
    return jsonify(metrics.history.snapshot(points=points))


@app.get("/api/processes")
@login_required
def api_processes():
    limit = request.args.get("limit", 20, type=int)
    return jsonify({"processes": metrics.get_processes(limit=limit)})


@app.get("/api/firewall")
@login_required
def api_firewall():
    return jsonify(firewall.get_firewall_rules())

# ---------------------------------------------------------------------------
# Container management
# ---------------------------------------------------------------------------

@app.get("/api/containers")
@login_required
def api_containers():
    try:
        return jsonify({"containers": dockerctl.list_containers()})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/images")
@login_required
def api_images():
    try:
        return jsonify({"images": dockerctl.list_images()})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/containers")
@login_required
def api_run_container():
    payload = request.get_json(silent=True) or {}
    image = (payload.get("image") or "").strip()
    if not image:
        return jsonify({"error": "image is required"}), 400
    try:
        cid = dockerctl.run_container(
            image,
            name=(payload.get("name") or "").strip() or None,
            ports=(payload.get("ports") or "").strip() or None,
        )
        return jsonify({"ok": True, "id": cid})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/containers/<cid>/<action>")
@login_required
def api_container_action(cid: str, action: str):
    actions = {
        "start": dockerctl.start_container,
        "stop": dockerctl.stop_container,
        "restart": dockerctl.restart_container,
    }
    if action not in actions:
        return jsonify({"error": "unknown action"}), 400
    try:
        actions[action](cid)
        return jsonify({"ok": True})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.delete("/api/containers/<cid>")
@login_required
def api_remove_container(cid: str):
    try:
        dockerctl.remove_container(cid)
        return jsonify({"ok": True})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/containers/<cid>/logs")
@login_required
def api_container_logs(cid: str):
    tail = request.args.get("tail", 200, type=int)
    try:
        return jsonify({"lines": dockerctl.get_container_logs(cid, tail=tail)})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.get("/api/containers/<cid>/stats")
@login_required
def api_container_stats(cid: str):
    try:
        return jsonify(dockerctl.get_container_stats(cid))
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/images/pull")
@login_required
def api_pull_image():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("image") or "").strip()
    if not name:
        return jsonify({"error": "image is required"}), 400
    try:
        msg = dockerctl.pull_image(name)
        return jsonify({"ok": True, "message": msg})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500


@app.delete("/api/images/<image_id>")
@login_required
def api_remove_image(image_id: str):
    force = request.args.get("force", "false").lower() == "true"
    try:
        dockerctl.remove_image(image_id, force=force)
        return jsonify({"ok": True})
    except dockerctl.DockerError as exc:
        return jsonify({"error": str(exc)}), 500

# ---------------------------------------------------------------------------
# Docker Compose stacks
# ---------------------------------------------------------------------------

@app.get("/api/compose")
@login_required
def api_compose_list():
    try:
        return jsonify({"stacks": compose.list_stacks()})
    except compose.ComposeError as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/compose/<stack>/<action>")
@login_required
def api_compose_action(stack: str, action: str):
    try:
        msg = compose.stack_action(stack, action)
        return jsonify({"ok": True, "message": msg})
    except compose.ComposeError as exc:
        return jsonify({"error": str(exc)}), 500

# ---------------------------------------------------------------------------
# Systemd service management
# ---------------------------------------------------------------------------

@app.get("/api/systemd")
@login_required
def api_systemd_list():
    units = [
        svc.get("systemd")
        for svc in get_services()
        if svc.get("systemd")
    ]
    # Also include well-known platform services if not already listed
    defaults = ["docker", "caddy", "ssh", "ufw", "tailscaled", "wg-quick@wg0"]
    for u in defaults:
        if u not in units:
            units.append(u)
    statuses = []
    for unit in units:
        try:
            statuses.append(systemd.get_service_status(unit))
        except systemd.SystemdError as exc:
            statuses.append({"unit": unit, "active": "unknown", "error": str(exc)})
    return jsonify({"services": statuses})


@app.post("/api/systemd/<unit>/<action>")
@login_required
def api_systemd_action(unit: str, action: str):
    try:
        systemd.service_action(unit, action)
        return jsonify({"ok": True})
    except (systemd.SystemdError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 500

# ---------------------------------------------------------------------------
# Recipe / role status
# ---------------------------------------------------------------------------

@app.get("/api/recipe")
@login_required
def api_recipe():
    """Return mounted and dormant modules from the recipe state."""
    from .recipe_state import read

    out = read(
        _PLATYPUS_RUNTIME_DIR / "state.yml",
        _PLATYPUS_RUNTIME_DIR / "roles",
    )
    return jsonify(out)


def parse_dashboard_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse dashboard CLI flags; defaults come from the environment."""
    parser = argparse.ArgumentParser(
        prog="platypus dashboard",
        description="Platypus web dashboard.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("DASHBOARD_HOST", "127.0.0.1"),
        help="bind address (default: DASHBOARD_HOST env var, else 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("DASHBOARD_PORT", "5050")),
        help="bind port (default: DASHBOARD_PORT env var, else 5050)",
    )
    parser.add_argument(
        "--hash-password",
        metavar="PASSWORD",
        help="print a DASHBOARD_PASSWORD_HASH string for PASSWORD and exit",
    )
    parser.add_argument(
        "--generate-password",
        action="store_true",
        help="generate a random one-time password when DASHBOARD_PASSWORD(_HASH) is unset",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help="use Flask's built-in development server instead of Waitress WSGI",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_dashboard_args(argv)
    if args.hash_password is not None:
        from werkzeug.security import generate_password_hash

        print(generate_password_hash(args.hash_password))
        return

    if not has_configured_credentials():
        if args.generate_password:
            generated = provision_runtime_password()
            user = os.environ.get("DASHBOARD_USER", "admin")
            print(
                f"Generated one-time dashboard password for {user!r}: {generated}",
                file=sys.stderr,
            )
        else:
            print(
                "Error: Refusing to start dashboard without credentials. "
                "Set DASHBOARD_PASSWORD_HASH (or DASHBOARD_PASSWORD), "
                "or pass --generate-password.",
                file=sys.stderr,
            )
            raise SystemExit(1)

    if not args.dev:
        try:
            import waitress

            waitress.serve(app, host=args.host, port=args.port, threads=8)
            return
        except ImportError:
            pass
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
