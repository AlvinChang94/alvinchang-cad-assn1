// Catalogue data source.
// Part 1: no apiUrl in config.json, so the catalogue is read from the static
// data/equipment.json file and filtered in the browser.
// Part 2+: config.json contains apiUrl, so the same calls go to the live API.
import { getConfig } from "./app.js";

export const CATEGORIES = ["Cameras", "Laptops", "VR headsets", "Electronics kits", "Event gear"];

let staticCache;

async function staticEquipment() {
  if (!staticCache) {
    const res = await fetch("data/equipment.json");
    if (!res.ok) throw new Error("Could not load the catalogue.");
    staticCache = await res.json();
  }
  return staticCache;
}

export async function listEquipment({ category = "", q = "", fresh = false } = {}) {
  const cfg = await getConfig();
  if (cfg.apiUrl) {
    const { apiGet } = await import("./api.js");
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (q) params.set("q", q);
    if (fresh) params.set("t", Date.now()); // skip the short browser cache after a change
    const data = await apiGet(`/equipment?${params}`, { auth: false });
    return data.items;
  }
  const needle = q.trim().toLowerCase();
  return (await staticEquipment()).filter((item) =>
    (!category || item.category === category) &&
    (!needle || `${item.name} ${item.description}`.toLowerCase().includes(needle)));
}
