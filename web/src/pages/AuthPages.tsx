import { FormEvent, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { safeNext } from "../format";
import { Field, GuestFrame, Notice } from "../ui";

export function LoginPage() {
  const { me, loading, refresh, meta } = useAuth();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const next = safeNext(params.get("next"));

  if (!loading && me) {
    return <Navigate to={next} replace />;
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      await refresh();
      navigate(next, { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "登录失败，请稍后重试。");
    } finally {
      setPending(false);
    }
  };

  return (
    <GuestFrame title="登录">
      <p className="lead">先登录，再填写密钥或做模拟购买。密钥和额度有一项就能出题，然后选出几道练习或出一套正式卷。{meta.name}的账号只保存在这台电脑上。</p>
      {params.get("registered") === "1" ? <Notice kind="ok">注册成功，请登录。</Notice> : null}
      {error ? <Notice kind="error">{error}</Notice> : null}
      <form onSubmit={onSubmit}>
        <Field label="邮箱">
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Field label="密码">
          <input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </Field>
        <button className="btn btn-primary" type="submit" disabled={pending}>
          {pending ? "正在登录…" : "登录"}
        </button>
      </form>
      <p className="switch">
        还没有账号？ <Link to="/register">注册</Link>
      </p>
    </GuestFrame>
  );
}

export function RegisterPage() {
  const { me, loading } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirm, setPasswordConfirm] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  if (!loading && me) {
    return <Navigate to="/" replace />;
  }

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, password, password_confirm: passwordConfirm }),
      });
      navigate("/login?registered=1", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "注册失败，请稍后重试。");
    } finally {
      setPending(false);
    }
  };

  return (
    <GuestFrame title="注册">
      <p className="lead">使用邮箱和密码。第一期不发送验证邮件，密码至少 8 位，并且同时包含字母和数字。</p>
      {error ? <Notice kind="error">{error}</Notice> : null}
      <form onSubmit={onSubmit}>
        <Field label="邮箱">
          <input
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </Field>
        <Field label="密码" hint="至少 8 位，同时包含字母和数字。">
          <input
            type="password"
            autoComplete="new-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </Field>
        <Field label="确认密码">
          <input
            type="password"
            autoComplete="new-password"
            required
            value={passwordConfirm}
            onChange={(event) => setPasswordConfirm(event.target.value)}
          />
        </Field>
        <button className="btn btn-primary" type="submit" disabled={pending}>
          {pending ? "正在注册…" : "注册"}
        </button>
      </form>
      <p className="switch">
        已有账号？ <Link to="/login">登录</Link>
      </p>
    </GuestFrame>
  );
}
