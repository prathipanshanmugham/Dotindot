import axios from "axios";
import { withLatest, withOnce } from "@/lib/latest";
import { API_ROOT, BASE } from "@/lib/base";

const api = withOnce(withLatest(axios.create({ baseURL: API_ROOT })));

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("dot_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// v4.0 stay signed in: when the 12-hour access token runs out, swap the 30-day device token for a new one and retry once.
// One refresh at a time, shared by every request that failed together.
let refreshing = null;
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } } };
export const refreshAccess = () => {
  const rt = store.get("dot_refresh");
  if (!rt) return Promise.reject(new Error("no refresh token"));
  if (!refreshing) {
    refreshing = axios.post(`${API_ROOT}/auth/refresh`, { refresh_token: rt })
      .then(({ data }) => { localStorage.setItem("dot_token", data.access_token); return data.access_token; })
      .finally(() => { setTimeout(() => { refreshing = null; }, 0); });
  }
  return refreshing;
};

// asked again and again, or not part of the page itself
const BACKGROUND = /^\/?(notifications|team-chat\/(unread|updates|bootstrap)|push\/|search|lookups)/;

// a page's information that couldn't be loaded: AppLayout says so and offers "Try again" (background checks stay quiet)
const failed = (cfg, err) => {
  if (String(cfg.method || "get").toLowerCase() === "get" && err.code !== "ERR_CANCELED" && (!err.response || err.response.status >= 500) && !BACKGROUND.test(String(cfg.url || ""))) {
    window.dispatchEvent(new CustomEvent("app-trouble", { detail: apiError(err) }));
  }
  return Promise.reject(err);
};

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    const cfg = err.config || {};
    const url = String(cfg.url || "");
    if (err.response?.status === 401 && !cfg._retried && !/\/auth\/(login|refresh)$/.test(url) && store.get("dot_refresh")) {
      try {
        const token = await refreshAccess();
        cfg._retried = true;
        cfg.headers = { ...(cfg.headers || {}), Authorization: `Bearer ${token}` };
        return api.request(cfg);
      } catch (e) {
        if (!e?.response || e.response.status >= 500 || e.response.status === 429) return failed(cfg, e);   // couldn't ask: still signed in
      }
    }
    if (err.response?.status === 401 && window.location.pathname !== `${BASE}/login`) {
      localStorage.removeItem("dot_token");
      localStorage.removeItem("dot_refresh");
      window.location.href = `${BASE}/login`;
    }
    if (err.response?.status === 403 && /permission for this module|restricted to super admins|is restricted/i.test(String(err.response?.data?.detail || ""))) {
      window.dispatchEvent(new CustomEvent("app-forbidden", { detail: err.response.data.detail }));
    }
    return failed(cfg, err);
  }
);
export default api;

export const formatINR = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

export const apiError = (e) => {
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => (x && typeof x.msg === "string" ? x.msg : JSON.stringify(x))).join(" ");
  const status = e?.response?.status;
  if (status === 502 || status === 503 || status === 504) return "The server is restarting or busy. Try again in a minute.";
  if (status === 413) return "That file is too large.";
  if (status >= 500) return "Something went wrong on our side. Try again, and tell your admin if it keeps happening.";
  if (!e?.response && (e?.code === "ERR_NETWORK" || /network error|timeout/i.test(e?.message || ""))) return "Can't reach the server. Check your internet connection and try again.";
  return e?.message || "Something went wrong";
};

export const daysUntil = (iso) => {
  if (!iso) return null;
  const diff = new Date(iso + "T00:00:00") - new Date(new Date().toDateString());
  return Math.round(diff / 86400000);
};

export const openReceipt = async (path) => {
  const res = await api.get(`/finance/receipts/${path}`, { responseType: "blob" });
  const url = URL.createObjectURL(res.data);
  window.open(url, "_blank");
};

/** The same for a download: its error message arrives inside a file. */
export const fileError = async (e) => {
  try { if (e?.response?.data instanceof Blob) { const d = JSON.parse(await e.response.data.text()).detail; if (typeof d === "string") return d; } } catch { /* not a message */ }
  return apiError(e);
};
