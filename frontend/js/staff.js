// Staff dashboard: loan queue (approve / reject / record return) and add equipment.
// Hiding this page from students is only for convenience: every staff action is
// also checked by the API (JWT authoriser + group check in the Lambda).
import { escapeHtml } from "./app.js";
import { apiGet, apiPost, fmtDate, fmtDay, fmtShort, STATUS_LABEL } from "./api.js";
import { currentUser, signIn } from "./auth.js";
import { CATEGORIES } from "./data.js";

const guard = document.getElementById("staff-guard");
const content = document.getElementById("staff-content");
const tabs = document.getElementById("queue-tabs");
const queueBody = document.getElementById("queue-body");
const queueMsg = document.getElementById("queue-msg");
const form = document.getElementById("add-form");
const addMsg = document.getElementById("add-msg");
const photo = document.getElementById("f-photo");
const preview = document.getElementById("f-preview");
const fields = document.getElementById("add-fields");
const done = document.getElementById("add-done");
let status = "REQUESTED";

function note(el, text, kind = "info") {
  el.className = `notice ${kind}`;
  el.textContent = text;
}

// ---------------------------------------------------------------- loan queue
const ACTIONS = {
  REQUESTED: [["approve", "Approve", "btn-ok"], ["reject", "Reject", "btn-danger"]],
  ON_LOAN: [["return", "Record return", "btn-primary"]],
  OVERDUE: [["return", "Record return", "btn-primary"]],
  RETURNED: [],
};

const CHEVRON = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

// One summary row per loan (what staff need to decide), plus a hidden row with the
// full record and its audit history, opened with Details.
function loanRows(l) {
  const id = escapeHtml(l.loanId);
  const dates = l.startDate
    ? `${fmtShort(l.startDate)} &rarr; ${fmtShort(l.dueDate)}`
    : `Due ${fmtShort(l.dueDate)}`;
  const detail = (label, value) => value ? `<div><dt>${label}</dt><dd>${value}</dd></div>` : "";
  return `
    <tr class="loan-row">
      <td><strong>${escapeHtml(l.equipmentName)}</strong></td>
      <td>${escapeHtml(l.borrowerName)}</td>
      <td class="nowrap">${dates}</td>
      <td><span class="badge ${escapeHtml(l.loanStatus)}">${STATUS_LABEL[l.loanStatus]}</span></td>
      <td><div class="queue-actions">
        ${ACTIONS[status].map(([a, label, cls]) =>
          `<button class="btn ${cls} btn-sm" data-action="${a}" data-id="${id}">${label}</button>`).join("")}
        <button class="btn btn-outline btn-sm details-toggle" aria-expanded="false" aria-controls="d-${id}"
          data-details="${id}">Details ${CHEVRON}</button>
      </div></td>
    </tr>
    <tr class="details-row" id="d-${id}" hidden>
      <td colspan="5">
        <dl class="loan-details">
          ${detail("Borrower", `${escapeHtml(l.borrowerName)}<br><a href="mailto:${escapeHtml(l.borrowerEmail)}">${escapeHtml(l.borrowerEmail).replace("@", "@<wbr>")}</a>`)}
          ${detail("Requested", fmtDate(l.requestDate))}
          ${detail("Collect", l.startDate ? fmtDay(l.startDate) : "")}
          ${detail("Due back", fmtDate(l.dueDate))}
          ${detail("Loan length", l.loanDays ? `${l.loanDays} day${l.loanDays == 1 ? "" : "s"}` : "")}
          ${detail("Approved", l.approvedAt ? `${fmtDate(l.approvedAt)} by ${escapeHtml(l.approvedBy || "")}` : "")}
          ${detail("Returned", l.returnedAt ? `${fmtDate(l.returnedAt)} to ${escapeHtml(l.returnedTo || "")}` : "")}
          ${detail("Loan ID", `<code>${id}</code>`)}
        </dl>
        <h3 class="history-title">History</h3>
        <div class="history" data-history="${id}"><p class="hint">Loading...</p></div>
      </td>
    </tr>`;
}

async function loadQueue() {
  queueBody.innerHTML = `<tr><td colspan="5">Loading...</td></tr>`;
  try {
    const { items } = await apiGet(`/loans?status=${status}`);
    queueBody.innerHTML = items.length ? items.map(loanRows).join("")
      : `<tr><td colspan="5">No loans with this status.</td></tr>`;
  } catch (err) {
    queueBody.innerHTML = "";
    note(queueMsg, err.message, "error");
  }
}

tabs.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-status]");
  if (!btn) return;
  status = btn.dataset.status;
  tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
  queueMsg.textContent = "";
  loadQueue();
});

queueBody.addEventListener("click", async (e) => {
  const act = e.target.closest("button[data-action]");
  const toggle = e.target.closest("button[data-details]");
  if (act) {
    act.disabled = true;
    try {
      const loan = await apiPost(`/loans/${encodeURIComponent(act.dataset.id)}/${act.dataset.action}`, {});
      note(queueMsg, `${loan.equipmentName} for ${loan.borrowerName || loan.borrowerEmail} is now ${STATUS_LABEL[loan.loanStatus]}.`, "ok");
      loadQueue();
    } catch (err) {
      note(queueMsg, err.message, "error");
      act.disabled = false;
    }
  } else if (toggle) {
    const row = document.getElementById(toggle.getAttribute("aria-controls"));
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    row.hidden = !open;
    const box = row.querySelector(".history");
    if (open && !box.dataset.loaded) {
      box.dataset.loaded = "1";
      loadHistory(box, toggle.dataset.details);
    }
  }
});

async function loadHistory(box, loanId) {
  try {
    const { items } = await apiGet(`/audit/loan/${encodeURIComponent(loanId)}`);
    box.innerHTML = `<ol>${items.map((a) =>
      `<li><span class="hint">${fmtDate(a.at)}</span> <strong>${escapeHtml(a.summary)}</strong> by ${escapeHtml(a.actor || "system")}</li>`).join("")}</ol>`;
  } catch (err) {
    box.innerHTML = `<p class="hint">${err.status === 404 ? "No history recorded for this loan yet." : escapeHtml(err.message)}</p>`;
  }
}

// ---------------------------------------------------------------- add equipment
document.getElementById("f-category").innerHTML = CATEGORIES.map((c) => `<option>${escapeHtml(c)}</option>`).join("");

const suggest = document.getElementById("f-suggest");
let uploadedKey = null;

// Upload as soon as a photo is chosen, then ask for the Rekognition result so the
// form can suggest a category. Staff confirm or change it before saving.
photo.addEventListener("change", async () => {
  const file = photo.files[0];
  uploadedKey = null;
  suggest.textContent = "";
  if (!file) { preview.hidden = true; return; }
  if (file.size > 5 * 1024 * 1024) {
    note(addMsg, "That photo is larger than 5 MB. Please choose a smaller one.", "error");
    photo.value = "";
    return;
  }
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
  try {
    suggest.textContent = "Checking photo...";
    uploadedKey = await uploadPhoto(file);
    const id = uploadedKey.split("/")[1];
    for (let i = 0; i < 10; i += 1) {
      await new Promise((r) => setTimeout(r, 1200));
      const a = await apiGet(`/uploads/${encodeURIComponent(id)}/analysis`);
      if (a.status === "PENDING") continue;
      if (a.status === "REJECTED") {
        suggest.textContent = `Photo rejected: ${a.reason}`;
        uploadedKey = null;
        photo.value = "";
        return;
      }
      if (a.suggestedCategory) {
        document.getElementById("f-category").value = a.suggestedCategory;
        suggest.textContent = `Category suggested from the photo: ${a.suggestedCategory}`;
      } else {
        suggest.textContent = "No category could be suggested from this photo. Please choose one.";
      }
      return;
    }
    suggest.textContent = "Photo uploaded. Analysis is taking longer than usual; please choose the category yourself.";
  } catch (err) {
    suggest.textContent = "";
    note(addMsg, err.message, "error");
  }
});

async function uploadPhoto(file) {
  const { imageKey, upload } = await apiPost("/uploads", { contentType: file.type });
  const fd = new FormData();
  Object.entries(upload.fields).forEach(([k, v]) => fd.append(k, v));
  fd.append("file", file); // must be the last field for S3 POST uploads
  const res = await fetch(upload.url, { method: "POST", body: fd });
  if (!res.ok) throw new Error("The photo upload was refused. Check the file type and size.");
  return imageKey;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!form.reportValidity()) return;
  const submit = document.getElementById("add-submit");
  submit.disabled = true;
  try {
    let imageKey = uploadedKey;
    if (photo.files[0] && !imageKey) {
      note(addMsg, "Uploading photo...");
      imageKey = await uploadPhoto(photo.files[0]);
    }
    const item = await apiPost("/equipment", {
      name: document.getElementById("f-name").value.trim(),
      category: document.getElementById("f-category").value,
      totalUnits: Number(document.getElementById("f-units").value),
      description: document.getElementById("f-desc").value.trim(),
      imageKey,
    });
    // Keep what was entered on screen, locked so it cannot be added twice by accident.
    note(addMsg, `Added "${item.name}" (${item.totalUnits} unit${item.totalUnits === 1 ? "" : "s"}). It is now in the catalogue.`, "ok");
    fields.disabled = true;
    submit.hidden = true;
    document.getElementById("add-view").href =
      `catalogue.html?category=${encodeURIComponent(item.category)}&item=${encodeURIComponent(item.equipmentId)}`;
    done.hidden = false;
    document.getElementById("add-view").focus();
  } catch (err) {
    note(addMsg, err.message, "error");
  } finally {
    submit.disabled = false;
  }
});

// "Add another item": clear the form for the next one.
document.getElementById("add-another").addEventListener("click", () => {
  form.reset();
  fields.disabled = false;
  preview.hidden = true;
  uploadedKey = null;
  suggest.textContent = "";
  addMsg.textContent = "";
  done.hidden = true;
  document.getElementById("add-submit").hidden = false;
  photo.focus();
});

// ---------------------------------------------------------------- start
const user = currentUser();
if (!user) {
  note(guard, "Please sign in with a staff account.");
  signIn();
} else if (!user.isStaff) {
  note(guard, "This page is for staff only. Your account does not have staff access.", "error");
} else {
  guard.textContent = "";
  content.hidden = false;
  loadQueue();
}

