// The requirement form: the list of acceptance criteria, and saving through the API.
"use strict";

const form = document.getElementById("requirement-form");
const list = document.getElementById("criteria");

function addCriterion() {
  const template = document.getElementById("criterion-template");
  list.append(template.content.cloneNode(true));
  list.lastElementChild.querySelector("input").focus();
}

async function save(event) {
  event.preventDefault();
  showError("");
  const fields = new FormData(form);
  const criteria = fields.getAll("criterion").map((text) => text.trim()).filter(Boolean);
  if (!fields.get("title").trim()) return showError("Please write a title.");
  if (!criteria.length) return showError("Please write at least one acceptance criterion.");

  const button = form.querySelector("[type=submit]");
  button.disabled = true; // a double click must not save twice
  try {
    const saved = await callApi(form.dataset.method, form.dataset.url, {
      title: fields.get("title"),
      description: fields.get("description"),
      priority: fields.get("priority"),
      epic_id: Number(fields.get("epic_id")),
      acceptance_criteria: criteria,
    });
    window.location.assign(`/ui/requirements/${Number(saved.id)}`);
  } catch (error) {
    showError(error.message);
    button.disabled = false;
  }
}

if (form) {
  form.addEventListener("submit", save);
  document.getElementById("add-criterion").addEventListener("click", addCriterion);

  list.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const row = button.closest("li");
    const { action } = button.dataset;
    if (action === "up" && row.previousElementSibling) row.previousElementSibling.before(row);
    if (action === "down" && row.nextElementSibling) row.nextElementSibling.after(row);
    if (action === "remove") {
      // Keep one row, so there is always a place to write.
      if (list.children.length > 1) row.remove();
      else row.querySelector("input").value = "";
    } else {
      button.focus();
    }
  });

  // Enter in a criterion adds the next one instead of saving the form.
  list.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && event.target.matches("input") && !event.isComposing) {
      event.preventDefault();
      addCriterion();
    }
  });
}
