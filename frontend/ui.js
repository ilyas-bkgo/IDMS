// Shared DOM, icon, form, and feedback helpers.

import { locale, t } from "./i18n.js";

const iconPaths = {
  check: "m5 12 4 4L19 6",
  sidebar: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z M8 5v14 M15 9l-3 3 3 3",
  dock: "M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z M14 5v14 M16.5 9h2 M16.5 12h2",
  lock: "M6 10h12v10H6z M8 10V7a4 4 0 0 1 8 0v3",
  shield: "M12 22s7-3.5 7-10V5l-7-3-7 3v7c0 6.5 7 10 7 10z M9 12l2 2 4-4",
  download: "M12 4v12m-4-4 4 4 4-4M5 17v3h14v-3",
  refresh: "M20 7v5h-5M4 17v-5h5M5 9a7 7 0 0 1 12-3l3 6M4 12l3 6a7 7 0 0 0 12-3",
  close: "M6 6l12 12 M18 6L6 18",
  send: "M12 19V5 M6 11l6-6 6 6",
  scales: "M12 3v17 M7 21h10 M4 7h16 M5 7l-3 6h6L5 7z M19 7l-3 6h6l-3-6z M3 13c0 2 4 2 4 0 M17 13c0 2 4 2 4 0",
  settings: "M11 3h2l.6 2.1 1.6.7 2-.9 1.4 1.4-.9 2 .7 1.6 2.1.6v2l-2.1.6-.7 1.6.9 2-1.4 1.4-2-.9-1.6.7-.6 2.1h-2l-.6-2.1-1.6-.7-2 .9-1.4-1.4.9-2-.7-1.6-2.1-.6v-2l2.1-.6.7-1.6-.9-2 1.4-1.4 2 .9 1.6-.7z M14.5 11.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0z",
  brand: "M5 3h9l5 5v13H5z M14 3v6h5 M8 13h8 M8 17h5",
  library: "M4 8h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z M5 5h14 M9 12h6",
  folder: "M3 8V6a2 2 0 0 1 2-2h4l3 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 11h18",
  spark: "M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z M5 15v6 M2 18h6 M20 2v6 M17 5h6",
  users: "M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2 M14 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0z M20 21v-2a4 4 0 0 0-3-4 M17 3a4 4 0 0 1 0 8",
  upload: "M12 16V3 M7 8l5-5 5 5 M4 16v4h16v-4",
  plus: "M12 5v14 M5 12h14",
  search: "M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z M16 16l4 4",
  filter: "M4 6h16l-6 7v5l-4 2v-7z",
  chevron: "M9 5l7 7-7 7",
  logout: "M10 17l5-5-5-5 M15 12H3 M13 4h7v16h-7",
};

export function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", iconPaths[name]);
  svg.append(path);
  return svg;
}

export function setButtonBusy(button, active) {
  button.disabled = active;
  if (active) button.setAttribute("aria-busy", "true");
  else button.removeAttribute("aria-busy");
}

export async function loadPanel(panelId, work) {
  const panel = el(panelId);
  panel.setAttribute("aria-busy", "true");
  try {
    return await work();
  } finally {
    panel.removeAttribute("aria-busy");
  }
}

export const el = id => document.getElementById(id);
export const roles = { employee: "Employee", manager: "Manager", admin: "Admin" };
export const levels = { restricted: "Restricted", department: "Department only", company: "Company-wide" };

export function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

export function options(select, choices, initial) {
  select.replaceChildren(...Object.entries(choices).map(([value, label]) => new Option(t(label), value)));
  if (initial !== undefined) select.value = initial;
}

const typingFrames = new WeakMap();

export function typeHeading(heading, message, animate = true) {
  cancelAnimationFrame(typingFrames.get(heading));
  const full = t(message);
  const text = heading.querySelector('[aria-hidden="true"]');
  heading.dataset.greeting = full;
  text.textContent = full;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  if (!animate || motion.matches) return;

  const letters = typeof Intl.Segmenter === "function"
    ? Array.from(new Intl.Segmenter(locale).segment(full), part => part.segment)
    : Array.from(full);
  const start = performance.now();
  text.textContent = "";
  function type(now) {
    if (heading.closest("[hidden]")) return;
    const count = motion.matches ? letters.length
      : Math.max(0, Math.floor((now - start - 90) / 24) + 1);
    text.textContent = letters.slice(0, count).join("");
    if (count < letters.length) typingFrames.set(heading, requestAnimationFrame(type));
  }
  typingFrames.set(heading, requestAnimationFrame(type));
}

export function reveal(...elements) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  // A short stagger lets the heading lead and keeps long lists responsive.
  elements.filter(element => !element.closest("[hidden]")).slice(0, 8).forEach((element, index) => {
    element.getAnimations().find(animation => animation.id === "idms-reveal")?.cancel();
    const entrance = element.animate(
      [{ opacity: .12, transform: "translateY(9px)" }, { opacity: 1, transform: "translateY(0)" }],
      { duration: 420, delay: Math.min(index, 4) * 38, easing: "cubic-bezier(.32,.52,.32,1)", fill: "backwards" },
    );
    entrance.id = "idms-reveal";
  });
}

export function confirmAction(title, description) {
  const dialog = el("confirm-action-dialog");
  dialog.returnValue = "";
  el("confirm-action-title").textContent = title;
  el("confirm-action-description").textContent = description;
  el("confirm-action-button").textContent = title;
  return new Promise(resolve => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    dialog.showModal();
  });
}

export function report(error, target) {
  if (error.name !== "AbortError") el(target).textContent = t(error.message);
}

export function onSubmit(formId, statusId, work) {
  el(formId).addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = event.submitter ?? form.querySelector('button:not([type]), button[type="submit"]');
    setButtonBusy(button, true);
    el(statusId).textContent = "";
    try {
      await work(form, new FormData(form));
    } catch (error) {
      report(error, statusId);
    } finally {
      setButtonBusy(button, false);
    }
  });
}

export function renderStaticIcons() {
  for (const element of document.querySelectorAll("[data-icon]")) element.prepend(icon(element.dataset.icon));
}
