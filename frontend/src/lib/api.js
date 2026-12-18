import axios from "axios";
import { API_ROOT, BASE } from "@/lib/base";

const api = axios.create({ baseURL: API_ROOT });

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
      } catch (e) { /* fall through to sign-in */ }
    }
    if (err.response?.status === 401 && window.location.pathname !== `${BASE}/login`) {
      localStorage.removeItem("dot_token");
      localStorage.removeItem("dot_refresh");
      window.location.href = `${BASE}/login`;
    }
    if (err.response?.status === 403 && /permission for this module|restricted to super admins|is restricted/i.test(String(err.response?.data?.detail || ""))) {
      window.dispatchEvent(new CustomEvent("app-forbidden", { detail: err.response.data.detail }));
    }
    return Promise.reject(err);
  }
);

export default api;

export const formatINR = (n) => "₹" + Number(n || 0).toLocaleString("en-IN");

export const apiError = (e) => {
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => (x && typeof x.msg === "string" ? x.msg : JSON.stringify(x))).join(" ");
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
