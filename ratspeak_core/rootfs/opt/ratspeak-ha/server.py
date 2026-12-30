"""The app's sidebar page, served to Home Assistant's ingress proxy only."""

import ipaddress
import json
import os
import pwd
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Isolated mode (-I) leaves this folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from configure import Configurator  # noqa: E402
from core import Core, CoreError  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
# What the page may do: the host command and the arguments it takes.
ACTIONS = {
    "pair": ("open_bridge_pairing", {}),
    "cancel-pairing": ("close_bridge_pairing", {}),
    "answer": ("answer_bridge_pairing", {"requestId": str, "approve": bool}),
    "remove-phone": ("remove_bridge_phone", {"phoneId": str}),
    "phone-access": ("set_bridge_phone_access", {"phoneId": str, "canChange": bool}),
}
INGRESS_PROXY = "172.30.32.2"
MAX_BODY = 4096
RETRY_SECONDS = 60


def log(message):
    print(message, flush=True)


def listening(port, tables=("/proc/net/tcp", "/proc/net/tcp6")):
    """Whether a local TCP socket listens on `port`."""
    for table in tables:
        try:
            with open(table, encoding="ascii") as file:
                rows = [line.split() for line in file.readlines()[1:]]
        except OSError:
            continue
        if any(row[3] == "0A" and int(row[1].rsplit(":", 1)[1], 16) == port for row in rows):
            return True
    return False


class App:
    def __init__(self, core, options):
        self.core = core
        self.options = options
        self.phase = "starting"
        self.problems = []
        self._lock = threading.Lock()
        self._cached = (0.0, None)
        self._pool = ThreadPoolExecutor(max_workers=4)

    def configure(self, configurator, sleep=time.sleep):
        """Applies the options, and again each minute while something fails."""
        while True:
            try:
                configurator.wait_ready()
                self.problems = configurator.apply()
            except Exception as error:  # noqa: BLE001 - the page must stay up
                self.problems = [str(error) or type(error).__name__]
                log(f"WARNING: {self.problems[0]}")
            self.phase = "problem" if self.problems else "ready"
            self.forget()
            if not self.problems:
                log("All options are applied.")
                return
            sleep(RETRY_SECONDS)

    def forget(self):
        with self._lock:
            self._cached = (0.0, None)

    def status(self):
        with self._lock:
            when, status = self._cached
            if status is None or time.monotonic() - when > 1.5:
                status = self._read_status()
                self._cached = (time.monotonic(), status)
        return {**status, "phase": self.phase, "problems": self.problems}

    def _read_status(self):
        def ask(command):
            return self._pool.submit(self.core.call, command, None, 15)

        asked = [ask(name) for name in ("api_propagation", "api_network_status", "api_bridge")]
        try:
            inbox, network, bridge = (job.result() for job in asked)
        except CoreError as error:
            return {"running": False, "error": str(error)}
        connections = [
            {
                "name": item["name"],
                "state": item["state"],
                "peers": item.get("peers"),
            }
            for way in network["ways"]
            for item in way["items"]
        ]
        if self.options.get("tcp_server"):
            port = int(self.options["tcp_port"])
            connections.append(
                {
                    "name": f"Incoming TCP, port {port}",
                    "state": "up" if listening(port) else "down",
                    "peers": None,
                }
            )
        hosting = inbox.get("hosting_status") or {}
        return {
            "running": True,
            "inbox": {
                "enabled": inbox["hosting_enabled"],
                "readiness": hosting.get("readiness"),
                "reason": hosting.get("reason"),
                "address": inbox["local_node_hash"],
                "messages": inbox["local_node_message_count"],
                "bytes": inbox["local_node_storage_bytes"],
                "limit_mb": inbox["hosting_options"]["storage_mb"],
            },
            "connections": connections,
            "phone": {
                "sharing": bridge["sharing"],
                "serving": bridge["serving"],
                "device_name": bridge["device_name"],
                "pairing": bridge["pairing"],
                "phones": bridge["phones"],
            },
        }

    def act(self, name, body):
        """Runs one of ACTIONS; ValueError for arguments it does not take."""
        command, takes = ACTIONS[name]
        if not isinstance(body, dict) or set(body) != set(takes):
            raise ValueError("wrong arguments")
        if any(type(body[key]) is not kind for key, kind in takes.items()):
            raise ValueError("wrong arguments")
        reply = self.core.call(command, body)
        self.forget()
        if name == "pair":
            return {key: reply[key] for key in ("text", "svg", "expires_in_seconds")}
        return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    server_version = "ratspeak-ha"
    sys_version = ""
    timeout = 30
    app = None
    allowed = frozenset({INGRESS_PROXY})

    def log_message(self, *_args):
        pass

    def reply(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'self'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def refused(self):
        if self.client_address[0] in self.allowed:
            return False
        self.close_connection = True
        self.reply(403, {"error": "Open this page from Home Assistant."})
        return True

    def do_GET(self):
        if self.refused():
            return
        path = self.path.split("?", 1)[0]
        if path == "/api/status":
            self.reply(200, self.app.status())
        elif path in FILES:
            name, kind = FILES[path]
            self.reply(200, (STATIC / name).read_bytes(), kind)
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        # An unread body must not be taken for the next request.
        self.close_connection = True
        if self.refused():
            return
        # Another site cannot send this header without a CORS permission.
        if self.headers.get("X-Ratspeak-HA") != "1":
            self.reply(403, {"error": "Missing header"})
            return
        name = self.path.removeprefix("/api/")
        if not self.path.startswith("/api/") or name not in ACTIONS:
            self.reply(404, {"error": "Not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= MAX_BODY:
                raise ValueError("wrong length")
            self.reply(200, self.app.act(name, json.loads(self.rfile.read(length) or b"{}")))
        except ValueError:
            self.reply(400, {"error": "Bad request"})
        except CoreError as error:
            self.reply(502, {"error": str(error)})


def ingress_address():
    """Where Home Assistant's proxy expects the page: (address, port)."""
    host, port = os.environ.get("RATSPEAK_HA_HOST"), os.environ.get("RATSPEAK_HA_PORT")
    if host and port:
        return host, int(port)
    request = urllib.request.Request(
        "http://supervisor/addons/self/info",
        headers={"Authorization": f"Bearer {os.environ['SUPERVISOR_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=10) as reply:
        info = json.load(reply)["data"]
    # Never a wildcard: this container shares the host's network.
    address = ipaddress.ip_address(info["ip_address"])
    if address.is_unspecified:
        raise RuntimeError("the Supervisor gave no internal address")
    return str(address), int(info["ingress_port"])


def drop_privileges(user="ratspeak"):
    entry = pwd.getpwnam(user)
    os.setgroups([])
    os.setgid(entry.pw_gid)
    os.setuid(entry.pw_uid)
    os.environ["HOME"] = entry.pw_dir
    os.environ.pop("SUPERVISOR_TOKEN", None)
    os.umask(0o077)


def main():
    # Both are read as root; everything after runs as the host's own user.
    options = json.loads(Path("/data/options.json").read_text(encoding="utf-8"))
    address = ingress_address()
    drop_privileges()
    core = Core()
    Handler.app = App(core, options)
    if proxy := os.environ.get("RATSPEAK_HA_PROXY"):
        Handler.allowed = frozenset({proxy})
    server = ThreadingHTTPServer(address, Handler)
    server.daemon_threads = True
    configurator = Configurator(core, options, "/data/app/managed.json", log=log)
    threading.Thread(target=Handler.app.configure, args=(configurator,), daemon=True).start()
    log(f"The page is served on {address[0]}:{address[1]}.")
    server.serve_forever()


if __name__ == "__main__":
    main()
