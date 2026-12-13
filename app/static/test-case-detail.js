// The test case page: steps (FR-11, FR-12), requirement links (FR-10) and copy (FR-13).
// Every change goes through the JSON API; then the live parts of the page are refreshed.
"use strict";

const stepForm = document.getElementById("step-form");
const stepList = document.getElementById("steps");
const linkForm = document.getElementById("link-form");
const apiUrl = stepForm.dataset.url;

let editedStep = null; // the id of the step in the form, or null for a new step
let busy = false;

// Runs one change at a time, so a double click cannot save twice. True when it worked.
async function change(method, path, body) {
  if (busy) return false;
  busy = true;
  showError("");
  try {
    await callApi(method, apiUrl + path, body);
    // The change is saved. If only the refresh fails, the next poll shows it.
    await refreshLiveParts().catch(() => {});
    return true;
  } catch (error) {
    showError(error.message);
    return false;
  } finally {
    busy = false;
  }
}

// Without a row the form adds a new step; with a row it edits that step.
function openStepForm(row) {
  stepForm.reset();
  editedStep = row ? row.dataset.step : null;
  if (row) {
    for (const cell of row.querySelectorAll("[data-field]")) {
      stepForm.elements[cell.dataset.field].value = cell.textContent;
    }
  }
  const number = row && row.cells[0].textContent;
  document.getElementById("step-heading").textContent = row ? t("Edit step {n}", { n: number }) : t("Add a step");
  document.getElementById("step-save").textContent = row ? t("Save step") : t("Add step");
  document.getElementById("step-cancel").hidden = !row;
  stepForm.elements.action.focus();
}

async function moveStep(row, action) {
  const ids = [...stepList.querySelectorAll("[data-step]")].map((r) => Number(r.dataset.step));
  const from = ids.indexOf(Number(row.dataset.step));
  const to = action === "up" ? from - 1 : from + 1;
  [ids[from], ids[to]] = [ids[to], ids[from]];
  if (!(await change("PUT", "/steps/order", { step_ids: ids }))) return;
  // The rows are new now: keep the keyboard focus on the step that moved.
  const moved = stepList.querySelector(`[data-step="${row.dataset.step}"]`);
  const button = moved && moved.querySelector(`[data-action="${action}"]`);
  if (button) (button.disabled ? moved.querySelector("button:enabled") : button).focus();
}

async function removeStep(row) {
  if (!window.confirm(t("Delete step {n}?", { n: row.cells[0].textContent }))) return;
  const id = row.dataset.step;
  if ((await change("DELETE", `/steps/${id}`)) && editedStep === id) openStepForm(null);
}

stepList.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const row = button.closest("[data-step]");
  const { action } = button.dataset;
  if (action === "edit") openStepForm(row);
  else if (action === "remove") removeStep(row);
  else moveStep(row, action);
});

stepForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(stepForm));
  if (!body.action.trim()) return showError("Please write an action.");
  const saved = editedStep
    ? await change("PATCH", `/steps/${editedStep}`, body)
    : await change("POST", "/steps", body);
  if (saved) openStepForm(null);
});

document.getElementById("step-cancel").addEventListener("click", () => openStepForm(null));

linkForm.addEventListener("submit", (event) => {
  event.preventDefault();
  change("PUT", `/requirements/${Number(new FormData(linkForm).get("requirement"))}`);
});

document.getElementById("requirements").addEventListener("click", (event) => {
  const button = event.target.closest("[data-unlink]");
  if (button) change("DELETE", `/requirements/${button.dataset.unlink}`);
});

document.getElementById("copy").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  showError("");
  try {
    const copy = await callApi("POST", `${apiUrl}/copy`);
    window.location.assign(`/ui/test-cases/${Number(copy.id)}`);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
});
