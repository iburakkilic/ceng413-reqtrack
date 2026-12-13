// Shared by every page. No framework and no build step.
//
//   <select data-autosubmit>              sends its form when the choice changes
//   <button data-delete="/api/path" ...>  asks, deletes through the JSON API, moves on
//   <main data-poll>                      live updates (FR-23), see refreshLiveParts
//   <details class="project-switcher">    closes on Escape or a click outside
"use strict";

const POLL_MS = 3000;

// Interface language, chosen with the EN / TR links (see app/i18n.py). Messages written
// here and the error texts of the JSON API are translated with t(); missing ones stay
// English. Use {n} for a value: t("Delete step {n}?", { n: 2 }).
const LANG = document.body.dataset.lang || "en";
const TR = {
  "The server could not be reached. Please try again.": "Sunucuya ulaşılamadı. Lütfen tekrar deneyin.",
  "Something went wrong (error {status}).": "Bir şeyler ters gitti (hata {status}).",
  "Please write a project name.": "Lütfen bir proje adı yazın.",
  "Please write an epic title.": "Lütfen bir epik başlığı yazın.",
  "Please write a title.": "Lütfen bir başlık yazın.",
  "Please write at least one acceptance criterion.": "Lütfen en az bir kabul kriteri yazın.",
  "Please enter your name.": "Lütfen adınızı girin.",
  "Please write an action.": "Lütfen bir eylem yazın.",
  "Close this sprint? It will become read-only.": "Sprint kapatılsın mı? Salt okunur olacak.",
  "Delete step {n}?": "{n}. adım silinsin mi?",
  "Edit step {n}": "{n}. adımı düzenle",
  "Add a step": "Adım ekle",
  "Save step": "Adımı kaydet",
  "Add step": "Adımı ekle",
  // Error texts of the JSON API.
  "archived project is read-only": "arşivlenen proje salt okunur",
  "epic belongs to another project": "epik başka bir projeye ait",
  "epic has requirements; archive it instead": "epiğin gereksinimleri var; onun yerine arşivleyin",
  "epic is archived (read-only)": "epik arşivlendi (salt okunur)",
  "epic not found": "epik bulunamadı",
  "invalid sprint state transition": "geçersiz sprint durumu değişikliği",
  "project already has an active sprint": "projenin zaten aktif bir sprinti var",
  "project is archived (read-only)": "proje arşivlendi (salt okunur)",
  "project is not empty; archive it instead": "proje boş değil; onun yerine arşivleyin",
  "project not found": "proje bulunamadı",
  "requirement belongs to another project": "gereksinim başka bir projeye ait",
  "requirement not found": "gereksinim bulunamadı",
  "requirement not in sprint": "gereksinim sprintte değil",
  "requirement's epic is archived (read-only)": "gereksinimin epiği arşivlendi (salt okunur)",
  "run not found": "koşu bulunamadı",
  "sprint belongs to another project": "sprint başka bir projeye ait",
  "sprint is closed": "sprint kapandı",
  "sprint is read-only": "sprint salt okunur",
  "sprint not found": "sprint bulunamadı",
  "step has recorded results; they must be kept": "adımın kayıtlı sonuçları var; korunmaları gerekir",
  "step not found": "adım bulunamadı",
  "step_ids must list every step of the test case exactly once": "step_ids test senaryosunun her adımını tam bir kez içermeli",
  "test case has no steps": "test senaryosunun adımı yok",
  "test case has runs; its history must be kept": "test senaryosunun koşuları var; geçmişi korunmalı",
  "test case not found": "test senaryosu bulunamadı",
};

function t(text, values = {}) {
  const template = (LANG === "tr" && TR[text]) || text;
  return template.replace(/\{(\w+)\}/g, (match, name) => (name in values ? values[name] : match));
}

// Calls the JSON API. Throws an Error with a readable message when it fails.
async function callApi(method, url, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error(t("The server could not be reached. Please try again."));
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorText(data, response.status));
  return data;
}

// FastAPI sends a text (404, 409) or a list of invalid fields (422) in "detail".
function errorText(data, status) {
  const detail = data && data.detail;
  if (typeof detail === "string") return t(detail);
  if (Array.isArray(detail)) {
    return detail.map((e) => `${e.loc.slice(1).join(" ")}: ${e.msg}`).join("; ");
  }
  return t("Something went wrong (error {status}).", { status });
}

// Every page that saves or deletes has an element with the id "form-error".
function showError(message) {
  const box = document.getElementById("form-error");
  box.textContent = t(message);
  box.hidden = !message;
  if (message) box.scrollIntoView({ block: "nearest" });
}

// Times arrive in UTC; show them in the viewer's own time zone.
function showLocalTimes(root) {
  for (const time of root.querySelectorAll("time[datetime]")) {
    time.textContent = new Date(time.dateTime).toLocaleString(LANG === "tr" ? "tr-TR" : "en-GB", {
      day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
  }
}

// Live updates: every few seconds load this page again in the background and replace the
// elements marked with data-live (each needs an id) whose content changed. Comparing the
// page itself means that nothing shown in a data-live element can stay out of date.
// The server keeps no state for this.
async function refreshLiveParts() {
  const response = await fetch(window.location.href, { cache: "no-store" });
  if (response.status === 404) window.location.reload(); // deleted by someone else
  if (!response.ok) return;
  const html = await response.text();
  const fresh = new DOMParser().parseFromString(html, "text/html");
  for (const element of document.querySelectorAll("[data-live]")) {
    const update = fresh.getElementById(element.id);
    if (!update) continue;
    showLocalTimes(update);
    // Unchanged parts stay as they are, so selected text and focus are not lost.
    if (!update.isEqualNode(element)) element.replaceChildren(...update.childNodes);
  }
}

async function poll() {
  try {
    if (!document.hidden) await refreshLiveParts();
  } catch {
    // Offline, or the server is restarting: try again next time.
  }
  setTimeout(poll, POLL_MS);
}

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-autosubmit]")) event.target.form.requestSubmit();
});

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-delete]");
  if (!button || !window.confirm(button.dataset.confirm)) return;
  button.disabled = true;
  try {
    await callApi("DELETE", button.dataset.delete);
    window.location.assign(button.dataset.next);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
});

// The project switcher (a <details> element) closes on a click outside it or on Escape.
document.addEventListener("click", (event) => {
  for (const open of document.querySelectorAll("details.project-switcher[open]")) {
    if (!open.contains(event.target)) open.open = false;
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  for (const open of document.querySelectorAll("details.project-switcher[open]")) {
    open.open = false;
    open.querySelector("summary").focus();
  }
});

showLocalTimes(document);
if (document.querySelector("[data-poll]")) setTimeout(poll, POLL_MS);
