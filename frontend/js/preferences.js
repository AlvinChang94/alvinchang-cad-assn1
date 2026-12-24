// Alert preferences: categories followed. Saving updates the user's SNS
// subscription filter policy on the server.
import { escapeHtml } from "./app.js";
import { api, apiGet } from "./api.js";
import { currentUser, signIn } from "./auth.js";

const status = document.getElementById("pref-status");
const form = document.getElementById("pref-form");
const cats = document.getElementById("pref-cats");
const msg = document.getElementById("pref-msg");

const STATUS_TEXT = {
  none: ["info", "Save your preferences to switch on email alerts. We will send a one-time confirmation email to your school address: click the link in it to start receiving alerts."],
  pending: ["info", "Check your inbox: click the confirmation link in the email from AWS Notifications to start receiving alerts."],
  confirmed: ["ok", "Email alerts are on."],
  "test-account": ["info", "This is a test account, so no emails are sent (alerts are still recorded)."],
};

function showStatus(sub) {
  const [kind, text] = STATUS_TEXT[sub] || STATUS_TEXT.none;
  status.className = `notice ${kind}`;
  status.textContent = text;
}

function render(prefs) {
  showStatus(prefs.subscription);
  cats.innerHTML = prefs.allCategories.map((c, i) => `
    <label style="font-weight:500;display:flex;gap:.5rem;align-items:center">
      <input type="checkbox" id="cat-${i}" value="${escapeHtml(c)}" ${prefs.categories.includes(c) ? "checked" : ""}
        style="width:1.2rem;height:1.2rem"> ${escapeHtml(c)}
    </label>`).join("");
  form.hidden = false;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const chosen = [...cats.querySelectorAll("input:checked")].map((i) => i.value);
  try {
    const prefs = await api("PUT", "/me/preferences", { body: { categories: chosen } });
    render(prefs);
    msg.className = "notice ok";
    msg.textContent = chosen.length ? `Saved. You will hear about new items in: ${chosen.join(", ")}.` : "Saved. You will only get loan reminders.";
  } catch (err) {
    msg.className = "notice error";
    msg.textContent = err.message;
  }
});

if (!currentUser()) {
  showStatus("none");
  signIn();
} else {
  apiGet("/me/preferences").then(render).catch((err) => {
    status.className = "notice error";
    status.textContent = err.message;
  });
}
