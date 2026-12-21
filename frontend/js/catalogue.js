// Catalogue page: category chips, search, result cards and a details dialog.
import { escapeHtml } from "./app.js";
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

async function load() {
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
    render(await listEquipment(state));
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
  if (hooks.renderRequest) hooks.renderRequest(slot, item, load);
  dialog.showModal();
});

document.getElementById("dlg-close").addEventListener("click", () => dialog.close());

renderChips();
load();
