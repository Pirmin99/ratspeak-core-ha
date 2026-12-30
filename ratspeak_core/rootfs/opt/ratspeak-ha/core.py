"""Calls the Ratspeak Core host through ratspeakctl."""

import json
import subprocess

DATA_DIR = "/data/ratspeak"


class CoreError(Exception):
    """The host refused a command or could not be reached."""


class Core:
    def __init__(self, data_dir=DATA_DIR, binary="ratspeakctl"):
        self._base = [binary, "--data-dir", data_dir]

    def call(self, command, args=None, timeout=60):
        argv = [*self._base, command]
        if args is not None:
            argv.append(json.dumps(args))
        # Errors name the command only: arguments and replies can hold secrets.
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise CoreError(f"{command}: no answer after {timeout} s") from None
        except OSError as error:
            raise CoreError(f"{command}: {error.strerror}") from None
        if done.returncode != 0:
            lines = done.stderr.strip().splitlines()
            why = lines[0].removeprefix("ratspeakctl: ") if lines else "failed"
            raise CoreError(f"{command}: {why}")
        try:
            return json.loads(done.stdout)
        except ValueError:
            raise CoreError(f"{command}: unreadable reply") from None
