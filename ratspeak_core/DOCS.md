# Ratspeak Core

Runs Ratspeak Core all the time, so that:

- the **Offline Inbox** keeps encrypted messages until their recipient is online;
- your **iPhone or iPad** can open this host's status page (**phone access**).

It does not make calls. Calls run directly between two devices with the Ratspeak
messenger. A recorded voice message is an ordinary message, so the inbox can keep it.

## Use the Offline Inbox

1. Start the app and open **Ratspeak** in the sidebar.
2. Wait until the inbox shows **Ready** and copy its address.
3. On each device, open Ratspeak → **Settings → Offline Inbox → Manual** and
   paste the address.

Your devices must be able to reach this host: on your home network, through the
same internet server, or directly by TCP.

Anyone on the network can use your inbox to store messages; they cannot read
them. **Exchange with other inboxes** passes messages between inboxes. If you turn
it off, you only receive messages that were sent to this inbox directly.

## Pair an iPhone or iPad

Android phones cannot pair in this version, but they can use the inbox.

1. In the sidebar page, choose **Add a phone**.
2. On the phone, open Ratspeak Core → **Network → Your devices → Computers → Add a
   device** and scan the code. It works for five minutes.
3. Approve the request only if both screens show the same six digits.

A paired phone can only look, until you turn on **Can change settings** for it.

## Connections

| Option | What it does |
|---|---|
| Local network | Finds Ratspeak devices at home. Your router must allow multicast between them. |
| Internet server | Connects out to Ruby or Emerald (run by Ratspeak), or to your own. No open port needed. |
| Incoming TCP connections | Your devices connect to this host's address on the chosen port. |
| Relay | Lets devices connected to this host reach the wider network through it. |

**Away from home:** the simplest ways are the internet server, or a VPN to your
home network and the TCP port. If you forward the TCP port on your router instead,
set **Private network name** and **passphrase** first and enter the same values on
your devices. Without them, anyone who finds the port can connect.

The app only changes connections it made itself. Options are applied when it starts,
so restart it after a change.

## Backups

Home Assistant stops the app briefly while it makes a backup.

The data is encrypted, but its key (`device.key`) is stored beside it, because a
server has no desktop keyring. Whoever has a backup of this app can therefore use
this host's identity. **Encrypt your Home Assistant backups.** Messages for other
people stay encrypted for their recipients.

Uninstalling the app can delete its data, including the identity and the inbox
address. Make a backup first if you want to keep them. Ratspeak Core cannot go
back to an earlier version after an update.

## Problems

- **The page says "Needs attention":** the message names the option that failed. The
  app tries again every minute.
- **A connection stays on "Connecting":** check the address, the port and your
  internet connection.
- **The TCP port shows "Offline":** another program may already use it. Choose another
  port.
- **The app does not start:** the Log tab names the reason.
