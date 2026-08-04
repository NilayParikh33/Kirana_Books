import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import api from "@/api";
import { dict } from "@/i18n";

const AppCtx = createContext(null);

export function AppProvider({ children }) {
  const [user, setUser] = useState(null);
  const [lang, setLang] = useState(() => localStorage.getItem("lang") || "en");
  const [loading, setLoading] = useState(true);

  const t = useCallback((k) => (dict[lang] && dict[lang][k]) || dict.en[k] || k, [lang]);

  useEffect(() => {
    const token = localStorage.getItem("token");
    if (!token) { setLoading(false); return; }
    api.get("/auth/me").then((r) => {
      setUser(r.data);
      if (r.data.language) { setLang(r.data.language); localStorage.setItem("lang", r.data.language); }
    }).catch(() => localStorage.removeItem("token")).finally(() => setLoading(false));
  }, []);

  const login = async (identifier, password) => {
    const r = await api.post("/auth/login", { identifier, password });
    localStorage.setItem("token", r.data.token);
    setUser(r.data.user);
    if (r.data.user.language) { setLang(r.data.user.language); localStorage.setItem("lang", r.data.user.language); }
    return r.data.user;
  };

  const register = async (payload) => {
    const r = await api.post("/auth/register", payload);
    localStorage.setItem("token", r.data.token);
    setUser(r.data.user);
    return r.data.user;
  };

  const logout = () => { localStorage.removeItem("token"); setUser(null); };

  const changeLang = async (l) => {
    setLang(l); localStorage.setItem("lang", l);
    if (user) { try { await api.patch("/auth/language", { language: l }); } catch (e) {} }
  };

  return (
    <AppCtx.Provider value={{ user, setUser, lang, setLang: changeLang, t, login, register, logout, loading }}>
      {children}
    </AppCtx.Provider>
  );
}

export const useApp = () => useContext(AppCtx);
