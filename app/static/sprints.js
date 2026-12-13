"use strict";

async function saveSprintAction(button, method, url, body, next) {
  button.disabled = true;
  showError("");
  try {
    const result = await callApi(method, url, body);
    window.location.assign(next(result));
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

document.addEventListener("submit", (event) => {
  const form = event.target;
  if (!form.matches("[data-sprint-create], [data-sprint-add]")) return;
  event.preventDefault();
  const button = form.querySelector("button[type=submit]");
  if (button.disabled) return;
  const data = new FormData(form);
  if (form.matches("[data-sprint-create]")) {
    const body = Object.fromEntries(data);
    body.project_id = Number(body.project_id);
    saveSprintAction(button, "POST", "/sprints", body, (sprint) => `/ui/sprints/${sprint.id}`);
  } else {
    const id = form.dataset.sprintAdd;
    const requirement = data.get("requirement_id");
    saveSprintAction(button, "PUT", `/sprints/${id}/requirements/${requirement}`, undefined,
      () => `/ui/sprints/${id}`);
  }
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-sprint-state]");
  if (!button || button.disabled) return;
  const { sprintState: id, nextState: state } = button.dataset;
  if (state === "closed" && !window.confirm(t("Close this sprint? It will become read-only."))) return;
  saveSprintAction(button, "PATCH", `/sprints/${id}/state`, { state },
    () => `/ui/sprints/${id}`);
});
