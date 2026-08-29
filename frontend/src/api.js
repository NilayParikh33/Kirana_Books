import axios from "axios";

/** Empty / unset = same origin (production behind one host). */
const BACKEND_URL = (process.env.REACT_APP_BACKEND_URL || "").replace(/\/$/, "");
export const API = BACKEND_URL ? `${BACKEND_URL}/api` : "/api";

const api = axios.create({ baseURL: API });

api.interceptors.request.use((cfg) => {
  const t = localStorage.getItem("token");
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  return cfg;
});

/** Drop stale API responses so deleted cards disappear without a full page reload. */
export function invalidateApiCache() {
  try {
    navigator.serviceWorker?.controller?.postMessage({ type: "INVALIDATE_API" });
  } catch {
    /* ignore */
  }
}

api.interceptors.response.use(
  (res) => {
    const method = (res.config?.method || "").toLowerCase();
    if (["post", "put", "patch", "delete"].includes(method)) invalidateApiCache();
    return res;
  },
  (err) => Promise.reject(err),
);

export async function fetchAuthBlob(path) {
  const token = localStorage.getItem("token");
  const res = await fetch(`${API}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw new Error("Failed");
  return res.blob();
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default api;
