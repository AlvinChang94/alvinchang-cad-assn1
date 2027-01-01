// My Loans page: the API only ever returns the signed-in user's own loans.
import { escapeHtml } from "./app.js";
import { apiGet, apiPost, fmtDate, fmtDay, STATUS_LABEL } from "./api.js";
import { currentUser, signIn } from "./auth.js";

const body = document.getElementById("loans-body");
const msg = document.getElementById("loans-msg");

function show(text, kind = "info") {
  msg.className = `notice ${kind}`;
  msg.textContent = text;
}

const sgToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Singapore" }).format(new Date()); // YYYY-MM-DD

// What the borrower can do next. Only a request can be cancelled online; everything
// else happens at the counter, so the cell says so instead of staying blank.
function actionCell(l) {
  if (l.loanStatus === "REQUESTED") {
    return `<button class="btn btn-outline btn-sm" data-cancel="${escapeHtml(l.loanId)}">Cancel request</button>`;
  }
  if (l.loanStatus === "ON_LOAN" && l.startDate > sgToday()) {
    return `<span class="hint">Approved. Collect from the counter on ${fmtDay(l.startDate)}</span>`;
  }
  if (l.loanStatus === "ON_LOAN") return `<span class="hint">Return to the counter by the due date</span>`;
  if (l.loanStatus === "OVERDUE") return `<span class="hint">Please return it to the counter now</span>`;
  return `<span aria-hidden="true">&mdash;</span><span class="visually-hidden">No action needed</span>`;
}

async function load() {
  try {
    const { items } = await apiGet("/loans/mine");
    if (!items.length) {
      body.innerHTML = `<tr><td colspan="6">You have no loans yet. <a href="catalogue.html">Browse the catalogue</a>.</td></tr>`;
      return;
    }
    body.innerHTML = items.map((l) => `
      <tr>
        <td>${escapeHtml(l.equipmentName)}</td>
        <td><span class="badge ${escapeHtml(l.loanStatus)}">${STATUS_LABEL[l.loanStatus] || escapeHtml(l.loanStatus)}</span></td>
        <td>${fmtDate(l.requestDate)}</td>
        <td>${l.startDate ? fmtDay(l.startDate) : "&mdash;"}</td>
        <td>${fmtDate(l.returnedAt || l.dueDate)}${l.returnedAt ? " (returned)" : ""}</td>
        <td>${actionCell(l)}</td>
      </tr>`).join("");
  } catch (err) {
    body.innerHTML = "";
    show(err.message, "error");
  }
}

body.addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-cancel]");
  if (!btn) return;
  btn.disabled = true;
  try {
    await apiPost(`/loans/${encodeURIComponent(btn.dataset.cancel)}/cancel`, {});
    show("Request cancelled. The unit has been released.", "ok");
    load();
  } catch (err) {
    show(err.message, "error");
    btn.disabled = false;
  }
});

const user = currentUser();
if (!user) {
  body.innerHTML = "";
  show("Please sign in to see your loans.");
  signIn();
} else if (user.isStaff) {
  // Staff do not borrow; their loan work is on the Staff dashboard.
  document.getElementById("loans-table").closest(".table-scroll").hidden = true;
  msg.className = "notice info";
  msg.innerHTML = 'Only students borrow equipment. Staff manage all loans from the <a href="staff.html">Staff dashboard</a>.';
} else {
  load();
}
