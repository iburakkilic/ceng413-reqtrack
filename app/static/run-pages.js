// Start runs and record step results through the existing JSON API.
"use strict";

const EXECUTED_BY_KEY = "reqtrack.executedBy";
const startRunForm = document.getElementById("start-run-form");

if (startRunForm) {
  const nameInput = startRunForm.elements.executed_by;
  try {
    nameInput.value = localStorage.getItem(EXECUTED_BY_KEY) || "";
  } catch {
    // Storage may be disabled; the form still works for this visit.
  }
  nameInput.addEventListener("input", () => {
    try {
      localStorage.setItem(EXECUTED_BY_KEY, nameInput.value);
    } catch {
      // Storage may be disabled; keep the current input without persistence.
    }
  });

  startRunForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError("");
    const executedBy = nameInput.value.trim();
    if (!executedBy) return showError("Please enter your name.");
    const sprintId = startRunForm.elements.sprint_id.value;
    const button = startRunForm.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const run = await callApi("POST", "/runs", {
        test_case_id: Number(startRunForm.dataset.testCaseId),
        executed_by: executedBy,
        sprint_id: sprintId ? Number(sprintId) : null,
      });
      window.location.assign(`/ui/runs/${Number(run.id)}`);
    } catch (error) {
      showError(error.message);
      button.disabled = false;
    }
  });
}

document.querySelectorAll(".run-result-form").forEach((form) => {
  form.addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-result]");
    if (!button) return;
    showError("");
    const buttons = [...form.querySelectorAll("button[data-result]")];
    buttons.forEach((item) => { item.disabled = true; });
    try {
      await callApi(
        "PUT",
        `/runs/${Number(form.dataset.runId)}/results/${Number(form.dataset.stepId)}`,
        {
          result: button.dataset.result,
          actual_result: form.elements.actual_result.value,
          note: form.elements.note.value,
        },
      );
      await refreshLiveParts().catch(() => {});
    } catch (error) {
      showError(error.message);
    } finally {
      buttons.forEach((item) => { item.disabled = false; });
    }
  });
});
