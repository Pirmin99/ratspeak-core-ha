import http.client
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "ratspeak_core/rootfs/opt/ratspeak-ha"
sys.path.insert(0, str(ROOT))

from core import Core, CoreError  # noqa: E402
from server import App, Handler, listening  # noqa: E402

REPLIES = {
    "api_propagation": {
        "hosting_enabled": True,
        "hosting_status": {"readiness": "ready", "reason": None},
        "local_node_hash": "ab" * 16,
        "local_node_message_count": 2,
        "local_node_storage_bytes": 10,
        "hosting_options": {"storage_mb": 500},
    },
    "api_network_status": {"ways": [{"kind": "tcp", "items": [{"name": "Ruby", "state": "up"}]}]},
    "api_bridge": {"sharing": True, "serving": True, "device_name": "pi", "pairing": None, "phones": []},
    "open_bridge_pairing": {"text": "code", "svg": "<svg/>", "expires_in_seconds": 300, "approve_automatically": False},
    "answer_bridge_pairing": {},
}


class FakeCore:
    def __init__(self):
        self.calls = []

    def call(self, command, args=None, timeout=60):
        self.calls.append((command, args))
        if command not in REPLIES:
            raise CoreError(f"{command}: refused")
        return REPLIES[command]


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.core = FakeCore()

        class TestHandler(Handler):
            app = App(self.core, {"tcp_server": False})
            allowed = frozenset({"127.0.0.1"})

        self.handler = TestHandler
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, headers=None):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        self.addCleanup(link.close)
        link.request(method, path, body, headers or {})
        reply = link.getresponse()
        return reply.status, reply.read()

    def post(self, path, body):
        return self.ask("POST", path, json.dumps(body), {"X-Ratspeak-HA": "1"})

    def test_serves_the_page_and_the_status(self):
        for path in ("/", "/app.js", "/style.css"):
            self.assertEqual(self.ask("GET", path)[0], 200)
        status = json.loads(self.ask("GET", "/api/status")[1])
        self.assertEqual(status["inbox"]["address"], "ab" * 16)
        self.assertEqual(status["connections"][0]["name"], "Ruby")

    def test_only_the_proxy_gets_in(self):
        self.handler.allowed = frozenset({"172.30.32.2"})
        self.assertEqual(self.ask("GET", "/api/status")[0], 403)
        self.assertEqual(self.post("/api/pair", {})[0], 403)
        self.assertEqual(self.core.calls, [])

    def test_changes_need_the_header(self):
        self.assertEqual(self.ask("POST", "/api/pair", "{}")[0], 403)
        self.assertEqual(self.ask("GET", "/api/pair")[0], 404)
        self.assertEqual(self.core.calls, [])

    def test_only_listed_commands_and_arguments_pass(self):
        for path, body in (
            ("/api/api_factory_reset", {}),
            ("/api/../pair", {}),
        ):
            self.assertEqual(self.post(path, body)[0], 404)
        for body in ({"approve": True}, {"requestId": "a", "approve": 1}, [], {"approve": True, "requestId": "a", "x": 1}):
            self.assertEqual(self.post("/api/answer", body)[0], 400)
        self.assertEqual(self.post("/api/pair", {"approveAutomatically": True})[0], 400)
        self.assertEqual(self.ask("POST", "/api/pair", "x" * 5000, {"X-Ratspeak-HA": "1"})[0], 400)
        self.assertEqual(self.core.calls, [])

    def test_actions_reach_the_host(self):
        code = json.loads(self.post("/api/pair", {})[1])
        self.assertEqual(code["svg"], "<svg/>")
        self.assertEqual(self.post("/api/answer", {"requestId": "a", "approve": True})[0], 200)
        self.assertEqual(self.core.calls[-1], ("answer_bridge_pairing", {"requestId": "a", "approve": True}))
        self.assertEqual(self.post("/api/remove-phone", {"phoneId": "a"})[0], 502)

    def test_files_outside_the_page_are_not_served(self):
        for path in ("/../server.py", "/server.py", "/%2e%2e/server.py"):
            self.assertEqual(self.ask("GET", path)[0], 404)

    def test_listening_reads_the_socket_table(self):
        self.assertTrue(listening(self.server.server_address[1]))
        self.assertFalse(listening(1))


class CoreTest(unittest.TestCase):
    def script(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "ctl"
        path.write_text(f"#!/bin/sh\n{text}\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return Core("/nowhere", os.fspath(path))

    def test_arguments_are_one_json_word(self):
        core = self.script("""printf '["%s", %s]' "$3" "$4" """)
        self.assertEqual(core.call("do", {"a": "$(id); 'x'"}), ["do", {"a": "$(id); 'x'"}])

    def test_errors_do_not_repeat_arguments(self):
        core = self.script('echo "ratspeakctl: bad: no" >&2; exit 1')
        with self.assertRaises(CoreError) as caught:
            core.call("do", {"passphrase": "hunter22"})
        self.assertEqual(str(caught.exception), "do: bad: no")

    def test_a_silent_host_times_out(self):
        with self.assertRaises(CoreError):
            self.script("exec sleep 5").call("do", timeout=0.2)


if __name__ == "__main__":
    unittest.main()
