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
const availableOnly = document.getElementById("available-only");

// The filters live in the URL (?category=Cameras&q=tripod&available=1), so a filtered
// view can be shared as a link and the Back button steps through earlier filters.
const state = {};
function readUrl() {
  const params = new URLSearchParams(location.search);
  state.category = params.get("category") || "";
  state.q = params.get("q") || "";
  state.available = params.get("available") === "1";
  qInput.value = state.q;
  availableOnly.checked = state.available;
}
readUrl();

let fetched = { key: null, items: [] }; // last API result, before the "Available now" filter
// A link such as catalogue.html?category=Cameras&item=<id> opens that item's details
// (used by the staff page after adding equipment).
let openOnLoad = new URLSearchParams(location.search).get("item");
let markReady;
const requestsReady = new Promise((resolve) => { markReady = resolve; }); // loan-request button set up
let lastItems = [];

// Optional hook so later parts (loan requests) can add a button to the dialog.
export const hooks = { renderRequest: null };

function renderChips() {
  chips.innerHTML = ["", ...CATEGORIES].map((cat) => `
    <li><button type="button" class="chip" data-category="${escapeHtml(cat)}"
      aria-pressed="${state.category === cat}">${cat ? escapeHtml(cat) : "All"}</button></li>`).join("");
}

// Availability badge: colour, icon AND words, so it never relies on colour alone.
const LOW_STOCK = 2; // 1-2 units left counts as low stock
const ICONS = {
  ok: '<path d="M3 8.5l3.2 3.2L13 5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
  low: '<path d="M8 3.2v6" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><circle cx="8" cy="12.6" r="1.3" fill="currentColor"/>',
  out: '<path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
};
function stockLabel(item) {
  const left = item.availableUnits;
  const [kind, text] = left < 1 ? ["out", "Currently out"]
    : left <= LOW_STOCK ? ["low", `Only ${left} left`]
    : ["ok", "Available"];
  return `<span class="avail avail-${kind}"><svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">${ICONS[kind]}</svg>${text}</span>` +
    `<span class="stock-count">${left} of ${item.totalUnits}<span class="visually-hidden"> units on the shelf</span></span>`;
}

function render() {
  const items = state.available ? fetched.items.filter((i) => i.availableUnits > 0) : fetched.items;
  lastItems = items;
  const n = `${items.length} item${items.length === 1 ? "" : "s"}`;
  const avail = state.available ? " available now" : "";
  const where = state.category ? ` in ${state.category}` : "";
  const what = state.q ? ` matching "${state.q}"` : "";
  count.textContent = `${n}${avail}${where}${what}`;
  if (!items.length) {
    grid.innerHTML = state.available && fetched.items.length
      ? `<div class="empty"><p>Everything here is out on loan right now. Untick <strong>Available now</strong> to see all items, or check back later.</p></div>`
      : `<div class="empty"><p>No equipment found. Try another category or search term.</p></div>`;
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
          <span class="availability">${stockLabel(item)}</span>
        </div>
        <button class="btn btn-outline btn-sm" type="button" data-details="${escapeHtml(item.equipmentId)}"
          aria-label="View details for ${escapeHtml(item.name)}">View details</button>
      </div>
    </article>`).join("");
}

function writeUrl(push) {
  const url = new URL(location.href);
  ["category", "q", "available"].forEach((k) => url.searchParams.delete(k));
  if (state.category) url.searchParams.set("category", state.category);
  if (state.q) url.searchParams.set("q", state.q);
  if (state.available) url.searchParams.set("available", "1");
  if (url.href === location.href) return;
  if (push) history.pushState(null, "", url);
  else history.replaceState(null, "", url);
}

// push: true for a user's own filter change (adds a Back-button step).
// Ticking "Available now" re-filters the items already loaded; no new request is needed.
async function load({ fresh = false, push = false } = {}) {
  writeUrl(push);
  msg.className = "notice";
  msg.textContent = "";
  const key = `${state.category}|${state.q}`;
  if (fresh || key !== fetched.key) {
    count.textContent = "Loading...";
    try {
      fetched = { key, items: await listEquipment({ category: state.category, q: state.q, fresh }) };
    } catch (err) {
      fetched = { key: null, items: [] };
      count.textContent = "";
      grid.innerHTML = "";
      msg.className = "notice error";
      msg.textContent = `Sorry, the catalogue could not be loaded (${err.message}). Please try again shortly.`;
      return;
    }
  }
  render();
  if (openOnLoad) {
    const item = fetched.items.find((i) => i.equipmentId === openOnLoad);
    openOnLoad = null;
    // Drop ?item= now, so a reload or Back does not open the details again.
    const url = new URL(location.href);
    url.searchParams.delete("item");
    history.replaceState(null, "", url);
    if (item) {
      await requestsReady;
      openDetails(item);
    }
  }
}

chips.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-category]");
  if (!btn) return;
  state.category = btn.dataset.category;
  renderChips();
  load({ push: true });
});

form.addEventListener("submit", (e) => {
  e.preventDefault();
  state.q = qInput.value.trim();
  load({ push: true });
});

availableOnly.addEventListener("change", () => {
  state.available = availableOnly.checked;
  load({ push: true });
});

// Back / Forward: restore the filters from the URL.
window.addEventListener("popstate", () => {
  readUrl();
  renderChips();
  load();
});

function openDetails(item) {
  document.getElementById("dlg-img").src = item.imageUrl;
  document.getElementById("dlg-img").alt = item.name;
  document.getElementById("dlg-title").textContent = item.name;
  document.getElementById("dlg-cat").textContent = item.category;
  document.getElementById("dlg-stock").innerHTML = stockLabel(item);
  document.getElementById("dlg-desc").textContent = item.description;
  const slot = document.getElementById("dlg-request");
  slot.innerHTML = "";
  if (hooks.renderRequest) hooks.renderRequest(slot, item, () => afterRequest(item));
  dialog.showModal();
}

// A request holds one unit, so show it gone from the shelf straight away, then
// refresh the grid from the server. The list is read from an index that can lag a
// moment behind the write, so it is never allowed to show the unit as still there.
async function afterRequest(item) {
  const left = Math.max(0, item.availableUnits - 1);
  document.getElementById("dlg-stock").innerHTML = stockLabel({ ...item, availableUnits: left });
  await load({ fresh: true });
  const listed = fetched.items.find((i) => i.equipmentId === item.equipmentId);
  if (listed && listed.availableUnits > left) {
    listed.availableUnits = left;
    render();
  }
}

grid.addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-details]");
  if (!btn) return;
  const item = lastItems.find((i) => i.equipmentId === btn.dataset.details);
  if (item) openDetails(item);
});

document.getElementById("dlg-close").addEventListener("click", () => dialog.close());

// Borrowing dates are Singapore calendar days. The API checks the same rules and
// refuses a request that breaks one, so these only guide the student.
const MIN_NOTICE_DAYS = 3;
const MAX_NOTICE_DAYS = 30;
const sgToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Singapore" }).format(new Date()); // YYYY-MM-DD
function addDays(date, n) {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

// Part 2: once the live API exists, the details dialog offers a loan request.
// One request token is created each time the dialog opens, so double-clicks and
// automatic retries all map to the same loan on the server (idempotency).
getConfig().then(async (cfg) => {
  if (!cfg.apiUrl) return;
  const { apiPost } = await import("./api.js");
  const { currentUser, signIn } = await import("./auth.js");
  hooks.renderRequest = (slot, item, reload) => {
    if (!currentUser()) {
      slot.innerHTML = `<button class="btn btn-primary" type="button">Sign in to request</button>`;
      slot.querySelector("button").addEventListener("click", () => signIn(`/catalogue.html?category=${encodeURIComponent(item.category)}`));
      return;
    }
    if (currentUser().isStaff) {
      slot.innerHTML = `<p class="notice info">Only students can borrow equipment. Manage loans from the <a href="staff.html">Staff dashboard</a>.</p>`;
      return;
    }
    if (item.availableUnits < 1) {
      slot.innerHTML = `<p class="notice info">All units are on loan or held for other requests, so this item cannot be requested for any dates until one is returned. Check back later.</p>`;
      return;
    }
    const token = crypto.randomUUID();
    const maxDays = cfg.maxLoanDays || 7;
    const first = addDays(sgToday(), MIN_NOTICE_DAYS);
    slot.innerHTML = `
      <form class="request-form" novalidate>
        <fieldset class="plain">
          <legend class="request-legend">When do you need it?</legend>
          <div class="date-row">
            <div class="field"><label for="req-start">Collect on</label>
              <input type="date" id="req-start" required min="${first}" max="${addDays(sgToday(), MAX_NOTICE_DAYS)}" value="${first}" aria-describedby="req-rules"></div>
            <div class="field"><label for="req-end">Return by</label>
              <input type="date" id="req-end" required aria-describedby="req-rules"></div>
          </div>
          <p class="hint" id="req-rules">Collect at least ${MIN_NOTICE_DAYS} days from today, and return 1 to ${maxDays} days later, by 5:30 pm.</p>
        </fieldset>
        <div class="form-actions"><button class="btn btn-primary" type="submit">Request this item</button></div>
        <div class="notice" role="status" aria-live="polite"></div>
      </form>`;
    const form = slot.querySelector("form");
    const start = form.querySelector("#req-start");
    const end = form.querySelector("#req-end");
    const btn = form.querySelector("button");
    const out = form.querySelector(".notice");
    // The return date must be 1 to maxDays days after the collection date.
    const fitEnd = () => {
      if (!start.value) return;
      end.min = addDays(start.value, 1);
      end.max = addDays(start.value, maxDays);
      if (!end.value || end.value < end.min || end.value > end.max) end.value = end.min;
    };
    start.addEventListener("change", fitEnd);
    fitEnd();
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!form.reportValidity()) return; // the browser explains which date is out of range
      btn.disabled = true;
      btn.textContent = "Requesting...";
      try {
        await apiPost("/loans", { equipmentId: item.equipmentId, requestToken: token,
          startDate: start.value, endDate: end.value }, { retry: true });
        out.className = "notice ok";
        out.innerHTML = `1 unit has been requested and held for you while staff approve it. See <a href="my-loans.html">My Loans</a>.`;
        btn.textContent = "Requested";
        form.querySelector("fieldset").disabled = true;
        reload();
      } catch (err) {
        out.className = "notice error";
        out.textContent = err.message;
        btn.textContent = "Request this item";
        btn.disabled = err.status === 409;
      }
    });
  };
}).finally(() => markReady());

renderChips();
load({ fresh: Boolean(openOnLoad) }); // a new item may be newer than the short catalogue cache
