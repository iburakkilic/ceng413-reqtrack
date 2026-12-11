// The test case form: title, preconditions and (for a new one) the linked requirements.
"use strict";

const form = document.getElementById("test-case-form");

async function save(event) {
  event.preventDefault();
  showError("");
  const fields = new FormData(form);
  if (!fields.get("title").trim()) return showError("Please write a title.");

  const body = { title: fields.get("title"), preconditions: fields.get("preconditions") };
  if (form.dataset.method === "POST") {
    body.project_id = Number(form.dataset.project);
    body.requirement_ids = fields.getAll("requirement").map(Number);
  }
  const button = form.querySelector("[type=submit]");
  button.disabled = true; // a double click must not save twice
  try {
    const saved = await callApi(form.dataset.method, form.dataset.url, body);
    window.location.assign(`/ui/test-cases/${Number(saved.id)}`);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

if (form) form.addEventListener("submit", save);
