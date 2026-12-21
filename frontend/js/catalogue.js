// Catalogue page: category chips, search, result cards and a details dialog.
import { escapeHtml, getConfig } from "./app.js";
import { CATEGORIES, listEquipment } from "./data.js";

const grid = document.getElementById("catalogue-grid");
const chips = document.getElementById("category-chips");
const count = document.getElementById("result-count");
const msg = document.getElementById("catalogue-msg");
const form = document.getElementById("search-form");
const qInput = document.getElementById("q");
const dialog = document.getElementById("item-dialog");

const params = new URLSearchParams(location.search);
const state = { category: params.get("category") || "", q: params.get("q") || "" };
qInput.value = state.q;
let lastItems = [];

// Optional hook so later parts (loan requests) can add a button to the dialog.
export const hooks = { renderRequest: null };

function renderChips() {
  chips.innerHTML = ["", ...CATEGORIES].map((cat) => `
    <li><button type="button" class="chip" data-category="${escapeHtml(cat)}"
      aria-pressed="${state.category === cat}">${cat ? escapeHtml(cat) : "All"}</button></li>`).join("");
}

function stockLabel(item) {
  return item.availableUnits > 0
    ? `<span class="stock ok">${item.availableUnits} of ${item.totalUnits} available</span>`
    : `<span class="stock none">None available</span>`;
}

function render(items) {
  lastItems = items;
  const where = state.category ? ` in ${state.category}` : "";
  const what = state.q ? ` matching "${state.q}"` : "";
  count.textContent = `${items.length} item${items.length === 1 ? "" : "s"}${where}${what}`;
  if (!items.length) {
    grid.innerHTML = `<div class="empty"><p>No equipment found. Try another category or search term.</p></div>`;
    return;
  }
  grid.innerHTML = items.map((item) => `
    <article class="card">
      <div class="card-media"><img src="${escapeHtml(item.imageUrl)}" alt="${escapeHtml(item.name)}"
        width="400" height="300" loading="lazy"></div>
      <div class="card-body">
        <h3>${escapeHtml(item.name)}</h3>
        <p>${escapeHtml(item.description)}</p>
        <div class="meta">
          <span class="tag">${escapeHtml(item.category)}</span>
          ${stockLabel(item)}
        </div>
        <button class="btn btn-outline btn-sm" type="button" data-details="${escapeHtml(item.equipmentId)}"
          aria-label="View details for ${escapeHtml(item.name)}">View details</button>
      </div>
    </article>`).join("");
}

async function load(fresh = false) {
  msg.className = "notice";
  msg.textContent = "";
  count.textContent = "Loading...";
  const url = new URL(location.href);
  url.searchParams.delete("category");
  url.searchParams.delete("q");
  if (state.category) url.searchParams.set("category", state.category);
  if (state.q) url.searchParams.set("q", state.q);
  history.replaceState(null, "", url);
  try {
    render(await listEquipment({ ...state, fresh }));
  } catch (err) {
    count.textContent = "";
    grid.innerHTML = "";
    msg.className = "notice error";
    msg.textContent = `Sorry, the catalogue could not be loaded (${err.message}). Please try again shortly.`;
  }
}

chips.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-category]");
  if (!btn) return;
  state.category = btn.dataset.category;
  renderChips();
  load();
});

form.addEventListener("submit", (e) => {
  e.preventDefault();
  state.q = qInput.value.trim();
  load();
});

grid.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-details]");
  if (!btn) return;
  const item = lastItems.find((i) => i.equipmentId === btn.dataset.details);
  if (!item) return;
  document.getElementById("dlg-img").src = item.imageUrl;
  document.getElementById("dlg-img").alt = item.name;
  document.getElementById("dlg-title").textContent = item.name;
  document.getElementById("dlg-cat").textContent = item.category;
  document.getElementById("dlg-stock").innerHTML = stockLabel(item);
  document.getElementById("dlg-desc").textContent = item.description;
  const slot = document.getElementById("dlg-request");
  slot.innerHTML = "";
  if (hooks.renderRequest) hooks.renderRequest(slot, item, () => load(true));
  dialog.showModal();
});

document.getElementById("dlg-close").addEventListener("click", () => dialog.close());

// Part 2: once the live API exists, the details dialog offers a loan request.
// One request token is created each time the dialog opens, so double-clicks and
// automatic retries all map to the same loan on the server (idempotency).
getConfig().then(async (cfg) => {
  if (!cfg.apiUrl) return;
  const { apiPost, fmtDate } = await import("./api.js");
  const { currentUser, signIn } = await import("./auth.js");
  hooks.renderRequest = (slot, item, reload) => {
    if (!currentUser()) {
      slot.innerHTML = `<button class="btn btn-primary" type="button">Sign in to request</button>`;
      slot.querySelector("button").addEventListener("click", () => signIn(`/catalogue.html?category=${encodeURIComponent(item.category)}`));
      return;
    }
    if (item.availableUnits < 1) {
      slot.innerHTML = `<p class="notice info">All units are on loan. Check back later.</p>`;
      return;
    }
    const token = crypto.randomUUID();
    slot.innerHTML = `<button class="btn btn-primary" type="button">Request this item</button><div class="notice" role="status" aria-live="polite"></div>`;
    const btn = slot.querySelector("button");
    const out = slot.querySelector(".notice");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      btn.textContent = "Requesting...";
      try {
        const loan = await apiPost("/loans", { equipmentId: item.equipmentId, requestToken: token }, { retry: true });
        out.className = "notice ok";
        out.innerHTML = `Requested. One unit is held for you while staff approve it (provisional due date ${escapeHtml(fmtDate(loan.dueDate))}). See <a href="my-loans.html">My loans</a>.`;
        btn.textContent = "Requested";
        reload();
      } catch (err) {
        out.className = "notice error";
        out.textContent = err.message;
        btn.textContent = "Request this item";
        btn.disabled = err.status === 409;
      }
    });
  };
});

renderChips();
load();
