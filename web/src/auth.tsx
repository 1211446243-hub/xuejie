import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { Me, MetaInfo } from "./types";

const FALLBACK_META: MetaInfo = {
  name: "学阶",
  author: "刘博宇SolarSystem",
  author_name: "刘博宇",
};

interface AuthValue {
  meta: MetaInfo;
  me: Me | null;
  loading: boolean;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [meta, setMeta] = useState<MetaInfo>(FALLBACK_META);
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    try {
      setMe(await api<Me>("/api/auth/me"));
    } catch {
      setMe(null);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.allSettled([api<MetaInfo>("/api/meta"), api<Me>("/api/auth/me")]).then((results) => {
      if (!active) {
        return;
      }
      if (results[0].status === "fulfilled") {
        setMeta(results[0].value);
        document.title = results[0].value.name;
      }
      setMe(results[1].status === "fulfilled" ? results[1].value : null);
      setLoading(false);
    });
    return () => {
      active = false;
    };
  }, []);

  const logout = async () => {
    await api("/api/auth/logout", { method: "POST" });
    setMe(null);
  };

  const value = useMemo(() => ({ meta, me, loading, refresh, logout }), [meta, me, loading]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) {
    throw new Error("认证状态尚未准备好");
  }
  return value;
}
