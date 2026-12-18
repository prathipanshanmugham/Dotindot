import { createContext, useContext, useEffect, useState } from "react";
import api from "@/lib/api";

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [perms, setPerms] = useState([]);
  const [loading, setLoading] = useState(true);
  const [ready, setReady] = useState(false);
  const [landing, setLanding] = useState("staff");
  const [views, setViews] = useState(["staff"]);

  const loadPerms = async () => {
    const [p, w] = await Promise.all([api.get("/me/permissions"), api.get("/dashboard/which")]);
    setPerms(p.data.permissions || []);
    setLanding(w.data.dashboard || "staff");
    setViews(w.data.views || [w.data.dashboard || "staff"]);
  };

  useEffect(() => {
    const token = localStorage.getItem("dot_token") || localStorage.getItem("dot_refresh");   // a device token signs you back in
    if (!token) {
      setLoading(false);
      setReady(true);
      return;
    }
    Promise.all([api.get("/auth/me"), loadPerms()])
      .then(([me]) => setUser(me.data))
      .catch(() => { localStorage.removeItem("dot_token"); localStorage.removeItem("dot_refresh"); })
      .finally(() => { setLoading(false); setReady(true); });
  }, []);

  // v4.1 two-step login: "don't ask again on this device" keeps one device token per email in this browser
  const trustMap = () => { try { return JSON.parse(localStorage.getItem("dot_trust") || "{}"); } catch { return {}; } };

  const finishLogin = async (data, email) => {
    localStorage.setItem("dot_token", data.access_token);
    if (data.refresh_token) localStorage.setItem("dot_refresh", data.refresh_token);
    if (data.device_token && email) {
      try { localStorage.setItem("dot_trust", JSON.stringify({ ...trustMap(), [email.trim().toLowerCase()]: data.device_token })); } catch { /* private mode */ }
    }
    try {
      await loadPerms();
    } catch (e) {
      setPerms([]);
    }
    setUser(data.user);
    return data.user;
  };

  /** Returns the user, or { twoFactor } when a code (or setting up the authenticator) comes next. */
  const login = async (email, password) => {
    const device_token = trustMap()[email.trim().toLowerCase()];
    const { data } = await api.post("/auth/login", { email, password, ...(device_token ? { device_token } : {}) });
    if (data.two_factor) return { twoFactor: data };
    return finishLogin(data, email);
  };

  const loginSecondStep = async ({ challenge, code, trust, email }) => {
    const { data } = await api.post("/auth/login/2fa", { challenge, code, trust_device: !!trust });
    const u = await finishLogin(data, email);
    return { user: u, backupCodes: data.backup_codes || null, backupLeft: data.backup_left };
  };

  const logout = async () => {
    try {
      await api.post("/auth/logout", { refresh_token: localStorage.getItem("dot_refresh") || undefined });
    } catch (e) {
      // ignore
    }
    localStorage.removeItem("dot_token");
    localStorage.removeItem("dot_refresh");
    setUser(null);
    setPerms([]);
  };

  const hasPerm = (...keys) => {
    if (user?.role === "super_admin") return true;
    return keys.some((k) => perms.includes(k));
  };

  return (
    <AuthContext.Provider value={{ user, perms, hasPerm, loading, ready, landing, views, refreshPerms: loadPerms, login, loginSecondStep, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
