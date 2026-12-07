// Project and epic forms, plus archive / unarchive actions through the JSON API.
"use strict";

const projectForm = document.getElementById("project-form");
const epicForm = document.getElementById("epic-form");

async function saveProject(event) {
  event.preventDefault();
  showError("");
  const fields = new FormData(projectForm);
  if (!fields.get("name").trim()) return showError("Please write a project name.");

  const button = projectForm.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const saved = await callApi(projectForm.dataset.method, projectForm.dataset.url, {
      name: fields.get("name"),
      description: fields.get("description"),
    });
    window.location.assign(`/ui/projects/${Number(saved.id)}`);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

async function saveEpic(event) {
  event.preventDefault();
  showError("");
  const fields = new FormData(epicForm);
  if (!fields.get("title").trim()) return showError("Please write an epic title.");

  const payload = {
    title: fields.get("title"),
    description: fields.get("description"),
    priority: fields.get("priority"),
  };
  if (epicForm.dataset.method === "POST") {
    payload.project_id = Number(epicForm.dataset.projectId);
  }

  const button = epicForm.querySelector("[type=submit]");
  button.disabled = true;
  try {
    const saved = await callApi(epicForm.dataset.method, epicForm.dataset.url, payload);
    window.location.assign(`/ui/projects/${Number(saved.project_id)}`);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

if (projectForm) projectForm.addEventListener("submit", saveProject);
if (epicForm) epicForm.addEventListener("submit", saveEpic);

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-archive]");
  if (!button) return;
  if (button.dataset.confirm && !window.confirm(button.dataset.confirm)) return;

  button.disabled = true;
  showError("");
  try {
    await callApi("PATCH", button.dataset.archive, {
      archived: button.dataset.archived === "true",
    });
    if (button.dataset.next) window.location.assign(button.dataset.next);
    else window.location.reload();
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
});
