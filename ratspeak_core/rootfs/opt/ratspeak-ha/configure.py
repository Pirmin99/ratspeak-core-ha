"""Brings the host in line with the app's options.

Only connections this app made (listed in its state file) are changed or
removed; any other connection in the profile is left alone.
"""

import hashlib
import json
import os
import time

from core import CoreError

LAN = "HA Local Network"
INTERNET = "HA Internet"
SERVER = "HA TCP Server"
OFFICIAL = {"ruby": "ratspeak-ruby", "emerald": "ratspeak-emerald"}
GROUPS = ("auto", "tcp_client", "tcp_server")
REMOVE = {
    "auto": "disable_auto_interface",
    "tcp_client": "remove_tcp_connection",
    "tcp_server": "remove_tcp_server",
}


class OptionError(Exception):
    """An option is missing or contradicts another."""


def wanted_connections(options):
    """What the options ask for: (group, settings) by role."""
    wanted = {}
    if options.get("lan_discovery"):
        wanted["lan"] = ("auto", {"name": LAN})
    internet = options.get("internet_server", "none")
    if internet in OFFICIAL:
        wanted["internet"] = ("tcp_client", {"official": OFFICIAL[internet]})
    elif internet == "custom":
        host, port = options.get("custom_host"), options.get("custom_port")
        if not host or not port:
            raise OptionError("internet_server is custom: set custom_host and custom_port")
        wanted["internet"] = (
            "tcp_client",
            {"name": INTERNET, "host": host, "port": int(port), "ifac_enabled": False},
        )
    if options.get("tcp_server"):
        settings = {
            "name": SERVER,
            "listen_ip": "0.0.0.0",
            "listen_port": int(options["tcp_port"]),
            "ifac_enabled": False,
        }
        network, passphrase = options.get("tcp_network_name"), options.get("tcp_passphrase")
        if network or passphrase:
            settings["ifac_enabled"] = True
            if network:
                settings["ifac_network_name"] = network
            if passphrase:
                settings["ifac_passphrase"] = passphrase
        wanted["server"] = ("tcp_server", settings)
    return wanted


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Configurator:
    def __init__(self, core, options, state_path, log=print, sleep=time.sleep):
        self.core = core
        self.options = options
        self.state_path = state_path
        self.log = log
        self.sleep = sleep
        try:
            with open(state_path, encoding="utf-8") as file:
                self.state = json.load(file)
        except (OSError, ValueError):
            self.state = {}
        self.state.setdefault("connections", {})

    def save(self):
        partial = f"{self.state_path}.new"
        with open(partial, "w", encoding="utf-8") as file:
            json.dump(self.state, file, indent=1)
            file.flush()
            os.fsync(file.fileno())
        os.replace(partial, self.state_path)

    def wait_ready(self, attempts=120):
        """Waits until the network runs, creating the identity on a new profile."""
        created = False
        last = "no answer"
        for _ in range(attempts):
            try:
                if not created and self.core.call("api_setup_status")["needs_setup"]:
                    name = self.options["display_name"]
                    made = self.core.call("api_setup_create", {"displayName": name})
                    if not made["ok"]:
                        raise CoreError(f"api_setup_create: {made.get('error')}")
                    self.core.call("api_setup_restart")
                    self.state["display_name"] = name
                    self.save()
                    self.log("Created this host's identity.")
                created = True
                last = self.core.call("api_startup_progress")["stage"]
                if last == "ready":
                    return
            except CoreError as error:
                last = str(error)
            self.sleep(1)
        raise CoreError(f"Ratspeak Core did not get ready: {last}")

    def apply(self):
        """Applies every option; returns what failed, as sentences."""
        problems = []
        for label, step in (
            ("Name", self.apply_name),
            ("Relay", self.apply_relay),
            ("Connections", self.apply_connections),
            ("Offline Inbox", self.apply_inbox),
            ("Phone access", self.apply_phone_access),
        ):
            try:
                step()
            except (CoreError, OptionError) as error:
                problems.append(f"{label}: {error}")
                self.log(f"WARNING: {label}: {error}")
        return problems

    def apply_name(self):
        name = self.options["display_name"]
        if self.state.get("display_name") != name:
            self.core.call("set_profile", {"displayName": name})
            self.state["display_name"] = name
            self.save()

    def apply_relay(self):
        mode = "on" if self.options.get("relay") else "off"
        if self.core.call("api_hub_interfaces")["transport"]["mode"] != mode:
            self.core.call("set_transport_mode", {"args": {"mode": mode}})

    def existing(self):
        hub = self.core.call("api_hub_interfaces")
        if hub.get("config_error"):
            raise CoreError(hub["config_error"])
        return {(group, item["name"]) for group in GROUPS for item in hub[group]}

    def apply_connections(self):
        wanted = wanted_connections(self.options)
        managed = self.state["connections"]
        existing = self.existing()
        failed = []
        # Remove first: a public server's place must be free before the next joins.
        for role, entry in list(managed.items()):
            current = (entry["group"], entry["name"])
            keep = role in wanted and entry["fingerprint"] == fingerprint(wanted[role])
            if keep and current in existing:
                continue
            try:
                if current in existing:
                    self.core.call(REMOVE[entry["group"]], {"name": entry["name"]})
                    self.wait_gone(current)
                    existing.discard(current)
                    self.log(f"Removed connection {entry['name']}.")
                del managed[role]
                self.save()
            except CoreError as error:
                failed.append(str(error))
        for role, (group, settings) in wanted.items():
            if role in managed:
                continue
            try:
                self.add(role, group, settings, existing)
            except CoreError as error:
                failed.append(str(error))
        if failed:
            raise CoreError("; ".join(failed))

    def wait_gone(self, connection):
        for _ in range(20):
            if connection not in self.existing():
                return
            self.sleep(0.5)
        raise CoreError(f"{connection[1]} is still being removed")

    def add(self, role, group, settings, existing):
        name = settings.get("name")
        # Left by a start that stopped before the state file was written.
        if name and (group, name) in existing:
            self.core.call(REMOVE[group], {"name": name})
            self.wait_gone((group, name))
        if group == "auto":
            self.core.call("enable_auto_interface", {"name": name})
        elif group == "tcp_server":
            self.core.call("add_tcp_server", {"args": settings})
        elif "official" in settings:
            reply = self.core.call("join_official_server", {"id": settings["official"]})
            name = reply["iface_name"]
            if (group, name) in existing:
                return  # Someone else's connection: use it, never remove it.
        else:
            self.core.call("add_tcp_connection", {"args": settings})
        self.state["connections"][role] = {
            "group": group,
            "name": name,
            "fingerprint": fingerprint((group, settings)),
        }
        self.save()
        self.log(f"Added connection {name}.")

    def apply_inbox(self):
        enabled = bool(self.options.get("offline_inbox"))
        status = self.core.call("api_propagation")
        if status["hosting_enabled"] != enabled:
            self.core.call("set_propagation_hosting", {"args": {"enabled": enabled}}, timeout=120)
        current = status["hosting_options"]
        # Peers chosen elsewhere stay as they are.
        options = {
            **current,
            "storage_mb": int(self.options["inbox_storage_mb"]),
            "autopeer": bool(self.options.get("inbox_peering")),
        }
        if enabled and options != current:
            self.core.call("set_propagation_hosting_options", {"args": options}, timeout=120)

    def apply_phone_access(self):
        enabled = bool(self.options.get("phone_access"))
        if self.core.call("api_bridge")["sharing"] != enabled:
            self.core.call("set_bridge_share", {"enabled": enabled})
