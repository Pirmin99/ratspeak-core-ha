import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "ratspeak_core/rootfs/opt/ratspeak-ha"
sys.path.insert(0, str(ROOT))

from configure import INTERNET, LAN, SERVER, Configurator  # noqa: E402
from core import CoreError  # noqa: E402

OPTIONS = {
    "display_name": "Home Assistant",
    "offline_inbox": True,
    "inbox_storage_mb": "500",
    "inbox_peering": True,
    "phone_access": True,
    "lan_discovery": True,
    "internet_server": "ruby",
    "tcp_server": True,
    "tcp_port": 4242,
    "relay": False,
}


class FakeCore:
    """Remembers what the real host would, and every change asked of it."""

    def __init__(self):
        self.setup = True
        self.hub = {"auto": [], "tcp_client": [], "tcp_server": [], "transport": {"mode": "off"}}
        self.hosting = False
        self.hosting_options = {"storage_mb": 500, "autopeer": True, "chosen_peers": ["ab"], "chosen_only": False}
        self.sharing = False
        self.changes = []
        self.broken = set()

    def call(self, command, args=None, timeout=60):
        if command in self.broken:
            raise CoreError(f"{command}: broken")
        reads = {
            "api_setup_status": lambda: {"needs_setup": self.setup},
            "api_startup_progress": lambda: {"stage": "ready"},
            "api_hub_interfaces": lambda: self.hub,
            "api_propagation": lambda: {"hosting_enabled": self.hosting, "hosting_options": self.hosting_options},
            "api_bridge": lambda: {"sharing": self.sharing},
        }
        if command in reads:
            return json.loads(json.dumps(reads[command]()))
        self.changes.append((command, args))
        return getattr(self, command)(**(args or {}))

    def add(self, group, name):
        assert name not in [item["name"] for item in self.hub[group]], f"duplicate {name}"
        self.hub[group].append({"name": name})
        return {"queued": True, "iface_name": name}

    def remove(self, group, name):
        self.hub[group] = [item for item in self.hub[group] if item["name"] != name]
        return {"queued": True}

    def api_setup_create(self, displayName):
        self.setup = False
        return {"ok": True}

    def api_setup_restart(self):
        return {}

    def set_profile(self, displayName):
        return {}

    def set_transport_mode(self, args):
        self.hub["transport"]["mode"] = args["mode"]

    def enable_auto_interface(self, name):
        return self.add("auto", name)

    def join_official_server(self, id):
        name = {"ratspeak-ruby": "Ruby", "ratspeak-emerald": "Emerald"}[id]
        if name in [item["name"] for item in self.hub["tcp_client"]]:
            return {"queued": False, "iface_name": name}
        return self.add("tcp_client", name)

    def add_tcp_connection(self, args):
        return self.add("tcp_client", args["name"])

    def add_tcp_server(self, args):
        return self.add("tcp_server", args["name"])

    def disable_auto_interface(self, name):
        return self.remove("auto", name)

    def remove_tcp_connection(self, name):
        return self.remove("tcp_client", name)

    def remove_tcp_server(self, name):
        return self.remove("tcp_server", name)

    def set_propagation_hosting(self, args):
        self.hosting = args["enabled"]

    def set_propagation_hosting_options(self, args):
        self.hosting_options = args

    def set_bridge_share(self, enabled):
        self.sharing = enabled


class ConfigureTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = str(Path(folder.name) / "managed.json")
        self.core = FakeCore()
        self.logged = []

    def start(self, **changed):
        self.core.changes = []
        run = Configurator(self.core, {**OPTIONS, **changed}, self.state, self.logged.append, lambda _: None)
        run.wait_ready()
        return run.apply()

    def names(self, group):
        return [item["name"] for item in self.core.hub[group]]

    def commands(self):
        return [name for name, _ in self.core.changes]

    def test_first_start_sets_everything_up(self):
        self.assertEqual(self.start(), [])
        self.assertEqual(self.names("auto"), [LAN])
        self.assertEqual(self.names("tcp_client"), ["Ruby"])
        self.assertEqual(self.names("tcp_server"), [SERVER])
        self.assertTrue(self.core.hosting and self.core.sharing)

    def test_an_unchanged_restart_changes_nothing(self):
        self.start()
        self.assertEqual(self.start(), [])
        self.assertEqual(self.core.changes, [])

    def test_changed_options_replace_only_their_connection(self):
        self.start()
        self.start(tcp_port=5000)
        self.assertEqual(self.commands(), ["remove_tcp_server", "add_tcp_server"])
        self.assertEqual(self.core.changes[1][1]["args"]["listen_port"], 5000)

    def test_a_new_passphrase_is_applied_and_never_stored_or_logged(self):
        self.start()
        self.start(tcp_network_name="home", tcp_passphrase="hunter22")
        args = self.core.changes[1][1]["args"]
        self.assertTrue(args["ifac_enabled"])
        self.assertEqual(args["ifac_passphrase"], "hunter22")
        self.assertNotIn("hunter22", Path(self.state).read_text() + "".join(self.logged))

    def test_switching_servers_leaves_the_old_one_first(self):
        self.start()
        self.start(internet_server="emerald")
        self.assertEqual(self.commands(), ["remove_tcp_connection", "join_official_server"])
        self.start(internet_server="custom", custom_host="example.org", custom_port=4242)
        self.assertEqual(self.names("tcp_client"), [INTERNET])

    def test_turning_everything_off(self):
        self.start()
        off = dict.fromkeys(("offline_inbox", "phone_access", "lan_discovery", "tcp_server"), False)
        self.assertEqual(self.start(internet_server="none", **off), [])
        self.assertEqual([self.names(g) for g in ("auto", "tcp_client", "tcp_server")], [[], [], []])
        self.assertFalse(self.core.hosting or self.core.sharing)

    def test_other_connections_are_never_touched(self):
        self.core.add("tcp_client", "Ruby")
        self.core.add("tcp_client", "Mine")
        self.start()
        self.start(internet_server="none")
        self.assertEqual(self.names("tcp_client"), ["Ruby", "Mine"])

    def test_a_lost_state_file_makes_no_duplicates(self):
        self.start()
        Path(self.state).unlink()
        self.assertEqual(self.start(), [])
        self.assertEqual(self.names("tcp_server"), [SERVER])

    def test_one_failure_does_not_stop_the_rest(self):
        self.core.broken.add("enable_auto_interface")
        problems = self.start()
        self.assertEqual(problems, ["Connections: enable_auto_interface: broken"])
        self.assertEqual(self.names("tcp_server"), [SERVER])
        self.assertTrue(self.core.hosting and self.core.sharing)
        self.core.broken.clear()
        self.assertEqual(self.start(), [])
        self.assertEqual(self.names("auto"), [LAN])

    def test_custom_server_needs_an_address(self):
        problems = self.start(internet_server="custom")
        self.assertIn("custom_host", problems[0])

    def test_inbox_options_keep_chosen_peers(self):
        self.start(inbox_storage_mb="1000", inbox_peering=False)
        self.assertEqual(
            self.core.hosting_options,
            {"storage_mb": 1000, "autopeer": False, "chosen_peers": ["ab"], "chosen_only": False},
        )

    def test_a_new_name_is_applied_once(self):
        self.start()
        self.start(display_name="Pi")
        self.assertEqual(self.core.changes, [("set_profile", {"displayName": "Pi"})])


if __name__ == "__main__":
    unittest.main()
