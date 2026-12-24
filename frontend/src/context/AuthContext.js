import { createContext, useCallback, useContext, useEffect, useState } from "react";
import api, { apiError } from "@/lib/api";

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [perms, setPerms] = useState([]);
  const [ready, setReady] = useState(false);
  const [trouble, setTrouble] = useState("");   // why the server couldn't tell us who this is
  const [landing, setLanding] = useState("staff");
  const [views, setViews] = useState(["staff"]);

  const loadPerms = async () => {
    const [p, w] = await Promise.all([api.get("/me/permissions"), api.get("/dashboard/which")]);
    setPerms(p.data.permissions || []);
    setLanding(w.data.dashboard || "staff");
    setViews(w.data.views || [w.data.dashboard || "staff"]);
    return p.data.permissions || [];
  };

  // Opening the app: who is this? Only a "no" from the server signs someone out (lib/api.js does that). When it can't be reached (no signal,
  // a restart), they stay signed in and see a notice that keeps trying.
  const start = useCallback(() => {
    if (!localStorage.getItem("dot_token") && !localStorage.getItem("dot_refresh")) {   // a device token signs you back in
      setReady(true);
      return Promise.resolve();
    }
    return Promise.all([api.get("/auth/me"), loadPerms()])
      .then(([me]) => { setUser(me.data); setTrouble(""); })
      .catch((e) => {
        if (e?.response && e.response.status < 500 && e.response.status !== 429) { localStorage.removeItem("dot_token"); localStorage.removeItem("dot_refresh"); setTrouble(""); }
        else setTrouble(apiError(e));
      })
      .finally(() => setReady(true));
  }, []);
  useEffect(() => { start(); }, [start]);
  useEffect(() => {
    if (!trouble) return undefined;
    const again = setInterval(() => { if (!document.hidden) start(); }, 10000);
    window.addEventListener("online", start);
    return () => { clearInterval(again); window.removeEventListener("online", start); };
  }, [trouble, start]);

  // v4.1 two-step login: "don't ask again on this device" keeps one device token per email in this browser
  const trustMap = () => { try { return JSON.parse(localStorage.getItem("dot_trust") || "{}"); } catch { return {}; } };

  const finishLogin = async (data, email) => {
    localStorage.setItem("dot_token", data.access_token);
    if (data.refresh_token) localStorage.setItem("dot_refresh", data.refresh_token);
    if (data.device_token && email) {
      try { localStorage.setItem("dot_trust", JSON.stringify({ ...trustMap(), [email.trim().toLowerCase()]: data.device_token })); } catch { /* private mode */ }
    }
    let who = data.user;                       // only a name and a role; the locations they work in or lead come with /auth/me
    try {
      const [me] = await Promise.all([api.get("/auth/me"), loadPerms()]);
      who = me.data;
    } catch (e) {
      setPerms([]);
    }
    setUser(who);
    return who;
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

  // In a location, its Staff change only what is theirs; its Manager, and people without set locations, everything (permissions.check_branch_write)
  const mayChange = (location, owner) => {
    const roles = user?.branch_assignments || [], old = user?.assigned_branches || [];
    if (user?.role === "super_admin" || (!roles.length && !old.length)) return true;
    const here = roles.find((a) => a.branch_id === location)?.branch_role || (roles.some((a) => a.branch_id === location) || old.includes(location) ? "staff" : null);
    return here === "manager" || (here === "staff" && (!owner || owner === user.id));
  };
  const hasPerm = (...keys) => {
    if (user?.role === "super_admin") return true;
    return keys.some((k) => perms.includes(k));
  };

  return (
    <AuthContext.Provider value={{ user, perms, hasPerm, mayChange, ready, trouble, retry: start, landing, views, refreshPerms: loadPerms, login, loginSecondStep, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
