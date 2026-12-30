"use strict";

const $ = (id) => document.getElementById(id);
const STATES = {
  up: ["Online", "good"],
  pending: ["Connecting", ""],
  paused: ["Paused", ""],
  off: ["Off", ""],
  down: ["Offline", "bad"],
};
// The code exists only in this page: a reload cannot show it again.
let qr = null;
let timer = 0;
let actionError = "";

function setText(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function size(bytes) {
  return bytes < 1e6 ? `${Math.ceil(bytes / 1e3)} kB` : `${(bytes / 1e6).toFixed(1)} MB`;
}

async function act(name, body = {}) {
  actionError = "";
  try {
    const reply = await fetch(`api/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Ratspeak-HA": "1" },
      body: JSON.stringify(body),
    });
    const answer = await reply.json();
    if (!reply.ok) throw new Error(answer.error);
    return answer;
  } catch (error) {
    actionError = `That did not work: ${error.message}`;
    return null;
  } finally {
    refresh();
  }
}

function onClick(button, run) {
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await run();
    } finally {
      button.disabled = false;
    }
  });
}

function showNotice(lines) {
  const text = lines.filter(Boolean).join("\n");
  setText("notice", text);
  $("notice").hidden = !text;
}

function showInbox(inbox) {
  const ready = inbox.enabled && inbox.readiness === "ready";
  setText("inbox-state", !inbox.enabled
    ? "Off. Turn on offline_inbox in the app's configuration."
    : ready
      ? "Ready. It keeps encrypted messages for you while your devices are offline."
      : `Not ready: ${inbox.reason || inbox.readiness || "starting"}`);
  $("inbox-details").hidden = !inbox.enabled || !inbox.address;
  if ($("address").value !== (inbox.address || "")) $("address").value = inbox.address || "";
  setText("messages", String(inbox.messages));
  setText("storage", `${size(inbox.bytes)} of ${inbox.limit_mb} MB`);
}

function phoneRow(phone) {
  const row = element("li");
  row.append(element("span", phone.name));
  const controls = element("div", "", "row");
  const label = element("label", "", "toggle");
  const box = element("input");
  box.type = "checkbox";
  box.checked = phone.can_change;
  box.addEventListener("change", () =>
    act("phone-access", { phoneId: phone.phone_id, canChange: box.checked }));
  label.append(box, "Can change settings");
  const remove = element("button", "Remove");
  remove.type = "button";
  remove.setAttribute("aria-label", `Remove ${phone.name}`);
  onClick(remove, async () => {
    if (confirm(`Remove ${phone.name}? It has to pair again to open this host's page.`)) {
      await act("remove-phone", { phoneId: phone.phone_id });
    }
  });
  controls.append(label, remove);
  row.append(controls);
  return row;
}

// Rebuilds a list only when its data changed, so focus and clicks survive polling.
function fill(id, items, build) {
  const key = JSON.stringify(items);
  if ($(id).dataset.key === key) return;
  $(id).dataset.key = key;
  $(id).replaceChildren(...items.map(build));
}

function showPhone(phone) {
  const window = phone.pairing;
  const pending = window && window.pending;
  if (!window) qr = null;
  setText("phone-state", !phone.sharing
    ? "Off. Turn on phone_access in the app's configuration."
    : phone.serving
      ? `Paired iPhones and iPads can open the page of “${phone.device_name}”.`
      : "Waiting for the network to start.");
  $("pair").hidden = !phone.sharing || Boolean(window);
  $("pairing").hidden = !window;
  $("qr-box").hidden = !qr;
  if (qr && $("qr").src !== qr) $("qr").src = qr;
  if (!qr) $("qr").removeAttribute("src");
  if (window) {
    const left = Math.max(1, Math.ceil(window.expires_in_seconds / 60));
    setText("countdown", qr
      ? `The code works for ${left} more minute${left === 1 ? "" : "s"}.`
      : "Pairing is open, but its code can only be shown once. Close pairing to get a new code.");
  }
  $("request").hidden = !pending;
  if (pending) {
    setText("request-name", pending.name);
    setText("request-code", pending.comparison_code);
    $("request").dataset.id = pending.request_id;
  }
  fill("phones", phone.phones.map(({ phone_id, name, can_change }) => ({ phone_id, name, can_change })), phoneRow);
}

function connectionRow(item) {
  const [text, tone] = STATES[item.state] || [item.state, ""];
  const row = element("li");
  const peers = item.peers === null ? "" : ` · ${item.peers} nearby`;
  row.append(element("span", item.name), element("span", text + peers, `state ${tone}`));
  return row;
}

function show(status) {
  const [text, tone] = !status.running
    ? ["Not running", "bad"]
    : { ready: ["Running", "good"], starting: ["Starting", ""], problem: ["Needs attention", "bad"] }[status.phase];
  setText("phase", text);
  $("phase").className = `state ${tone}`;
  showNotice([actionError, ...status.problems, status.running || status.phase === "starting" ? "" : status.error]);
  if (!status.running) return;
  showInbox(status.inbox);
  showPhone(status.phone);
  fill("connections", status.connections.length ? status.connections : [{ name: "No connections", state: "off", peers: null }], connectionRow);
}

async function refresh() {
  clearTimeout(timer);
  let pairing = false;
  try {
    const reply = await fetch("api/status");
    if (!reply.ok) throw new Error(`status ${reply.status}`);
    const status = await reply.json();
    show(status);
    pairing = Boolean(status.running && status.phone.pairing);
  } catch (error) {
    setText("phase", "Not reachable");
    $("phase").className = "state bad";
    showNotice([`The app did not answer (${error.message}). Check that it is running.`]);
  }
  clearTimeout(timer);
  timer = setTimeout(refresh, document.hidden ? 30000 : pairing ? 2000 : 5000);
}

onClick($("pair"), async () => {
  const code = await act("pair");
  if (code) {
    qr = `data:image/svg+xml,${encodeURIComponent(code.svg)}`;
    refresh();
  }
});
onClick($("cancel"), () => act("cancel-pairing"));
onClick($("approve"), () => act("answer", { requestId: $("request").dataset.id, approve: true }));
onClick($("refuse"), () => act("answer", { requestId: $("request").dataset.id, approve: false }));
$("copy").addEventListener("click", async () => {
  $("address").select();
  // Without HTTPS the browser offers no clipboard API.
  try {
    await navigator.clipboard.writeText($("address").value);
  } catch {
    document.execCommand("copy");
  }
  $("copy").textContent = "Copied";
  setTimeout(() => { $("copy").textContent = "Copy"; }, 2000);
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
refresh();
