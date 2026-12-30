# Ratspeak Core for Home Assistant

A Home Assistant app (add-on) that runs [Ratspeak Core](https://github.com/ratspeak/ratspeak-core)
on a Raspberry Pi 5 (or any `aarch64` or `amd64` machine) as an always-on
**Offline Inbox**, with **phone access** for iPhone and iPad.

This is an unofficial package. It downloads the official `ratspeakd` release and
checks its SHA-256; it changes nothing in it.

## Install

**From this repository:** in the app store, open ⋮ → Repositories and add
`https://github.com/Pirmin99/ratspeak-core-ha`.

**As a local app:** copy the `ratspeak_core` folder into the local apps folder
(the `addons` share of the Samba app, or `/addons` over SSH), then choose
⋮ → Check for updates in the app store.

Then install **Ratspeak Core**, turn on **Watchdog**, and start it. See
[DOCS.md](ratspeak_core/DOCS.md) for how to use it.

## Tests

```bash
python3 tests/test_configure.py
python3 tests/test_server.py
docker build --build-arg BUILD_ARCH=amd64 --build-arg BUILD_VERSION=1.0.3 ratspeak_core
```

## Updating Ratspeak Core

Change `RATSPEAK_VERSION` and both checksums in `ratspeak_core/Dockerfile` (from the
release's `checksums-headless.txt`), and `version` in `ratspeak_core/config.yaml`.
Ratspeak Core cannot go back to an earlier version, so make a backup first.

## Licences

Ratspeak Core is under the Reticulum License. Its phone access is under the PolyForm
Noncommercial License, and its voice part is also non-commercial. The notices are in
the image under `/usr/share/doc/ratspeak-core`. Check them before you publish a
prebuilt image.
