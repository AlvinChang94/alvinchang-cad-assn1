// Small API client: adds the sign-in token, retries temporary failures with
// exponential backoff and jitter, and turns error responses into readable messages.
import { getConfig } from "./app.js";
import { getIdToken, signIn } from "./auth.js";

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const RETRYABLE = new Set([429, 502, 503, 504]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// POST is only retried when the caller says it is safe (e.g. loan requests carry
// an idempotency token, so a retry can never create a second loan).
export async function api(method, path, { body, auth = true, retry = method === "GET" } = {}) {
  const cfg = await getConfig();
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const token = await getIdToken();
    if (!token) {
      await signIn();
      throw new ApiError(401, "UNAUTHENTICATED", "Please sign in.");
    }
    headers.Authorization = `Bearer ${token}`;
  }
  const attempts = retry ? 4 : 1;
  for (let i = 0; i < attempts; i += 1) {
    let res;
    try {
      res = await fetch(`${cfg.apiUrl}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (networkErr) {
      if (i === attempts - 1) throw new ApiError(0, "NETWORK", "Cannot reach the server. Check your connection and try again.");
      await sleep(2 ** i * 300 + Math.random() * 200);
      continue;
    }
    if (RETRYABLE.has(res.status) && i < attempts - 1) {
      await sleep(2 ** i * 300 + Math.random() * 200);
      continue;
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const fallback = res.status === 401 ? "Your session has expired. Please sign in again."
        : res.status === 403 ? "You do not have permission to do that." : "Something went wrong. Please try again.";
      throw new ApiError(res.status, data.error || "ERROR", data.message || fallback);
    }
    return data;
  }
  throw new ApiError(503, "UNAVAILABLE", "The service is busy. Please try again shortly.");
}

export const apiGet = (path, opts) => api("GET", path, opts);
export const apiPost = (path, body, opts) => api("POST", path, { ...opts, body });
export const apiPatch = (path, body, opts) => api("PATCH", path, { ...opts, body });

export function fmtDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-SG", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

// A calendar day such as "2027-01-05" -> "Tue, 5 Jan 2027" (the collection date has no time).
export function fmtDay(date) {
  if (!date) return "";
  return new Date(`${date}T12:00:00+08:00`).toLocaleDateString("en-SG", {
    weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Singapore" });
}

// Short form for table summaries: a day ("2027-01-05") or a time (ISO) -> "Tue 5 Jan".
export function fmtShort(value) {
  if (!value) return "";
  const when = value.length === 10 ? new Date(`${value}T12:00:00+08:00`) : new Date(value);
  return when.toLocaleDateString("en-SG", { weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Singapore" })
    .replace(",", "");
}

export const STATUS_LABEL = {
  REQUESTED: "Requested", ON_LOAN: "On loan", OVERDUE: "Overdue", RETURNED: "Returned",
  REJECTED: "Rejected", CANCELLED: "Cancelled", EXPIRED: "Expired",
};
