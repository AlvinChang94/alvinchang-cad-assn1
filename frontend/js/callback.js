import { handleCallback } from "./auth.js";

handleCallback().catch((err) => {
  const msg = document.getElementById("cb-msg");
  msg.className = "notice error";
  msg.textContent = err.message;
});
