// Coordinate session warnings with the deadlines enforced by FastAPI.

import { api } from "./api.js";
import { expireSession } from "./auth.js";
import { t } from "./i18n.js";
import { state } from "./state.js";
import { el, report } from "./ui.js";

const WARNING_MS = 5 * 60_000;
const ACTIVITY_INTERVAL_MS = 15_000;
let clock;
let timer;
let activityTimer;

export function stopSessionClock() {
  clearTimeout(timer);
  clearTimeout(activityTimer);
  clock = null;
  el("session-warning").close();
}

export function startSessionClock(timing) {
  stopSessionClock();
  clock = {};
  applyTiming(timing);
  tick();
}

function applyTiming(timing) {
  clock.absolute = Date.parse(timing.expires_at);
  clock.idle = Date.parse(timing.idle_expires_at);
  clock.offset = Date.parse(timing.server_now) - Date.now();
  if (clock.warning === "idle" && serverNow() < clock.idle - WARNING_MS) {
    clock.warning = null;
    el("session-warning").close();
  }
}

function serverNow() {
  return Date.now() + clock.offset;
}

function schedule(delay) {
  clearTimeout(timer);
  timer = setTimeout(tick, Math.max(delay, 0));
}

async function syncTiming(activity = false) {
  const current = clock;
  if (!current || current.syncing) return;
  current.syncing = true;
  if (activity) current.lastActivityRequest = Date.now();
  let retry = false;
  try {
    // GET timing reads the deadlines. POST activity renews only the idle deadline.
    const timing = await api(activity ? "/api/account/session/activity" : "/api/account/session/timing",
      activity ? { method: "POST", headers: { "X-IDMS-Activity": "1" } } : undefined);
    if (clock !== current) return;
    applyTiming(timing);
    if (!activity && serverNow() >= current.idle - WARNING_MS) current.verifiedIdle = current.idle;
  } catch (error) {
    if (clock !== current) return;
    if (serverNow() >= Math.min(current.absolute, current.idle)) {
      expireSession();
    } else {
      if (current.idle < current.absolute && serverNow() >= current.idle - WARNING_MS) {
        showWarning("idle", current.idle - serverNow());
      }
      if (current.warning === "idle") report(error, "session-warning-status");
      retry = true;
    }
  } finally {
    if (clock === current) {
      current.syncing = false;
      if (retry) schedule(Math.min(10_000, Math.min(current.absolute, current.idle) - serverNow()));
      else tick();
    }
  }
}

function showWarning(kind, remaining) {
  const dialog = el("session-warning");
  if (clock.warning !== kind || !dialog.open) {
    const idle = kind === "idle";
    el("session-warning-title").textContent = t(idle ? "Still working?" : "Your session is about to expire");
    el("session-warning-action").textContent = t(idle ? "Continue working" : "Dismiss");
    el("session-warning-status").textContent = "";
    clock.warning = kind;
    if (!dialog.open) dialog.showModal();
  }
  const seconds = Math.max(0, Math.ceil(remaining / 1_000));
  const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  el("session-warning-detail").textContent = t(kind === "idle"
    ? "You’ll be signed out in {time} unless you continue."
    : "Sign in again when your session ends in {time}.", { time });
}

function tick() {
  clearTimeout(timer);
  if (!clock || clock.syncing) return;
  const now = serverNow();
  if (now >= Math.min(clock.absolute, clock.idle)) {
    if (el("session-warning").open) el("session-warning-action").disabled = true;
    void syncTiming();
    return;
  }
  el("session-warning-action").disabled = false;
  if (clock.absolute <= clock.idle && now >= clock.absolute - WARNING_MS) {
    if (!clock.dismissedAbsolute) showWarning("absolute", clock.absolute - now);
    schedule(Math.min(1_000, clock.absolute - now));
  } else if (now >= clock.idle - WARNING_MS) {
    if (clock.verifiedIdle !== clock.idle) void syncTiming();
    else {
      showWarning("idle", clock.idle - now);
      schedule(Math.min(1_000, clock.idle - now));
    }
  } else {
    schedule(Math.min(clock.absolute, clock.idle) - WARNING_MS - now);
  }
}

function recordActivity() {
  if (!clock || document.hidden || clock.warning === "idle") return;
  if (serverNow() >= clock.idle - WARNING_MS) {
    tick();
    return;
  }
  clearTimeout(activityTimer);
  activityTimer = setTimeout(() => {
    if (!clock || document.hidden || clock.warning === "idle") return;
    if (serverNow() >= clock.idle - WARNING_MS) tick();
    else if (clock.syncing) recordActivity();
    else void syncTiming(true);
  }, Math.max(0, ACTIVITY_INTERVAL_MS - (Date.now() - (clock.lastActivityRequest ?? 0))) + (clock.syncing ? 500 : 0));
}

export function bindSessionClock() {
  for (const event of ["keydown", "pointerdown", "scroll", "input"]) {
    document.addEventListener(event, recordActivity, { capture: true, passive: true });
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.user && clock) void syncTiming();
  });
  el("session-warning").addEventListener("cancel", event => event.preventDefault());
  el("session-warning-action").addEventListener("click", () => {
    if (clock?.warning === "idle") void syncTiming(true);
    else if (clock) {
      clock.dismissedAbsolute = true;
      clock.warning = null;
      el("session-warning").close();
    }
  });
}
