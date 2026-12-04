import { useState } from "react";
import { NavLink, Navigate, Outlet, useLocation } from "react-router-dom";
import { ApiError, api } from "./api";
import { useAuth } from "./auth";

export function PulseDots() {
  return (
    <span className="pulse" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}

export function Notice({ kind, children }: { kind: "error" | "ok" | "info"; children: React.ReactNode }) {
  return (
    <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint ? <small>{hint}</small> : null}
    </label>
  );
}

export function GuestFrame({ title, children }: { title: string; children: React.ReactNode }) {
  const { meta } = useAuth();
  return (
    <main className="guest" id="main">
      <section className="guest-hall">
        <p className="guest-kicker">本机练习</p>
        <p className="guest-name">{meta.name}</p>
        <p className="guest-line lead">按学段出题，做完再看解析。</p>
        <p className="colophon">作者 {meta.author_name}</p>
      </section>
      <section className="guest-card">
        <h1>{title}</h1>
        {children}
      </section>
    </main>
  );
}

export function RequireAuth() {
  const { me, loading } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <main className="loading-line" id="main">
        <p role="status">正在确认登录状态…</p>
      </main>
    );
  }
  if (!me) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  return <Outlet />;
}

function RoleChoice() {
  const { refresh } = useAuth();
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");

  const choose = async (role: "author" | "examinee") => {
    setPending(role);
    setError("");
    try {
      await api("/api/auth/role", { method: "PUT", body: JSON.stringify({ role }) });
      await refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "没有保存身份。");
    } finally {
      setPending("");
    }
  };

  return (
    <div className="page">
      <p className="eyebrow">身份</p>
      <h1>先选一个身份。</h1>
      <p className="lead">同一个账号可以在页面顶部切换。出题人负责出几道练习、出一套正式卷和换题，做题人只做已经保存的套卷。</p>
      {error ? <Notice kind="error">{error}</Notice> : null}
      <div className="role-choice">
        <button className="role-card" type="button" disabled={pending !== ""} onClick={() => void choose("author")}>
          <strong>出题人</strong>
          <span>出几道练习、出一套正式卷、换题，并把套卷保存成可练习。</span>
        </button>
        <button className="role-card" type="button" disabled={pending !== ""} onClick={() => void choose("examinee")}>
          <strong>做题人</strong>
          <span>做这个账号里已经保存为可练习的套卷。</span>
        </button>
      </div>
    </div>
  );
}

export function Layout() {
  const { meta, me, logout, refresh } = useAuth();
  const location = useLocation();
  const [roleError, setRoleError] = useState("");
  const role = me?.role || "";
  const relaxed = location.pathname === "/settings" || location.pathname === "/store";

  const switchRole = (next: "author" | "examinee") => {
    if (next === role) {
      return;
    }
    setRoleError("");
    void api("/api/auth/role", { method: "PUT", body: JSON.stringify({ role: next }) })
      .then(() => refresh())
      .catch((err: unknown) => setRoleError(err instanceof ApiError ? err.message : "没有切换身份。"));
  };

  return (
    <div className="shell">
      <header className="mast">
        <NavLink className="brand" to="/" end>
          <strong>{meta.name}</strong>
          <small>作者 {meta.author_name}</small>
        </NavLink>
        <nav aria-label="主导航">
          {role ? (
            <NavLink to="/" end>
              首页
            </NavLink>
          ) : null}
          {role === "author" ? <NavLink to="/practice">出练习</NavLink> : null}
          {role === "author" ? <NavLink to="/papers/new">出一套</NavLink> : null}
          {role === "author" ? (
            <NavLink to="/papers" end>
              已出的卷
            </NavLink>
          ) : null}
          {role === "examinee" ? <NavLink to="/papers">练习</NavLink> : null}
          {role ? <NavLink to="/records">记录</NavLink> : null}
          <NavLink to="/store">商店</NavLink>
          <NavLink to="/settings">设置</NavLink>
        </nav>
        <div className="mast-user">
          {role ? (
            <div className="role-switch" role="group" aria-label="身份">
              <button type="button" className={role === "author" ? "is-on" : ""} aria-pressed={role === "author"} onClick={() => switchRole("author")}>
                出题人
              </button>
              <button type="button" className={role === "examinee" ? "is-on" : ""} aria-pressed={role === "examinee"} onClick={() => switchRole("examinee")}>
                做题人
              </button>
            </div>
          ) : null}
          {me ? <p className="mast-status">{me.has_key ? "已保存密钥" : "未保存密钥"} · 模拟额度 {me.quota_remaining} 次</p> : null}
          <span>{me?.email}</span>
          <button
            className="text-btn"
            type="button"
            onClick={() => {
              void logout().catch(() => undefined);
            }}
          >
            退出
          </button>
        </div>
      </header>
      {roleError ? (
        <p className="hint" role="alert">
          {roleError}
        </p>
      ) : null}
      <main id="main">
        {!role && !relaxed ? <RoleChoice /> : <Outlet />}
      </main>
    </div>
  );
}
