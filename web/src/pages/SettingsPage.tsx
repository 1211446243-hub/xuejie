import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import type { SettingsInfo } from "../types";
import { Notice } from "../ui";

export function SettingsPage() {
  const { me, refresh } = useAuth();
  const [info, setInfo] = useState<SettingsInfo | null>(null);
  const [provider, setProvider] = useState("deepseek");
  const [baseUrl, setBaseUrl] = useState("");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [message, setMessage] = useState("");
  const [kind, setKind] = useState<"ok" | "error" | "info">("info");
  const [pending, setPending] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);

  const load = () =>
    api<SettingsInfo>("/api/settings").then((data) => {
      setInfo(data);
      setProvider(data.provider || "deepseek");
      const preset = data.providers.find((item) => item.id === (data.provider || "deepseek"));
      setBaseUrl(data.base_url || preset?.base_url || "");
      setModel(data.model || preset?.model || "");
    });

  useEffect(() => {
    load().catch((err: unknown) => {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "设置没有加载出来。");
    });
  }, []);

  const payload = () => ({ provider, base_url: baseUrl, model, api_key: apiKey });

  const onProvider = (id: string) => {
    setProvider(id);
    const preset = info?.providers.find((item) => item.id === id);
    if (preset && id !== "custom") {
      setBaseUrl(preset.base_url);
      setModel(preset.model);
    }
    if (id === "custom") {
      setBaseUrl("");
      setModel("");
    }
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setPending("save");
    setMessage("");
    try {
      const result = await api<{ detail: string }>("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload()),
      });
      setApiKey("");
      setKind("ok");
      setMessage(result.detail);
      await load();
      await refresh();
    } catch (err) {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "保存失败。");
    } finally {
      setPending("");
    }
  };

  const test = async () => {
    setPending("test");
    setMessage("");
    try {
      const result = await api<{ ok: boolean; detail: string }>("/api/settings/test", {
        method: "POST",
        body: JSON.stringify(payload()),
      });
      setKind(result.ok ? "ok" : "error");
      setMessage(result.detail);
    } catch (err) {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "测试失败。");
    } finally {
      setPending("");
    }
  };

  const clear = async () => {
    if (!confirmClear) {
      setConfirmClear(true);
      return;
    }
    setPending("clear");
    try {
      const result = await api<{ detail: string }>("/api/settings/key", { method: "DELETE" });
      setApiKey("");
      setConfirmClear(false);
      setKind("info");
      setMessage(result.detail);
      await load();
      await refresh();
    } catch (err) {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "清除失败。");
    } finally {
      setPending("");
    }
  };

  return (
    <div className="page">
      <p className="eyebrow">本机</p>
      <h1>设置</h1>
      <h2>身份</h2>
      <p className="lead">当前是{me?.role === "examinee" ? "做题人" : me?.role === "author" ? "出题人" : "未选择"}。在页面顶部切换出题人或做题人，切换不会删除已出的题。</p>
      <h2>自备密钥</h2>
      <p className="lead">
        密钥只发给本机后端，并加密后按账号分开保存。输入框不会回显完整密钥。也可以不填密钥，改到
        <Link to="/store">商店</Link>做模拟购买。
      </p>
      {info ? (
        <p className="hint">
          {info.has_key ? info.key_hint : "尚未保存密钥"} · 模拟额度剩余 {info.quota_remaining} 次
          {info.platform_configured ? " · 本机平台接口已配置" : " · 本机平台接口未配置"}
        </p>
      ) : null}
      {message ? <Notice kind={kind}>{message}</Notice> : null}
      {confirmClear ? (
        <Notice kind="info">清除后，如果没有模拟额度，就不能出题。再点一次「清除密钥」确认。</Notice>
      ) : null}
      <form onSubmit={save}>
        <fieldset className="plain" disabled={pending !== ""}>
          <label className="field">
            <span>接口提供商</span>
            <select value={provider} onChange={(event) => onProvider(event.target.value)}>
              {(info?.providers ?? []).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Base URL</span>
            <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https:// 开头" />
          </label>
          <label className="field">
            <span>模型名</span>
            <input value={model} onChange={(event) => setModel(event.target.value)} />
          </label>
          <label className="field">
            <span>API 密钥</span>
            <input
              type="password"
              autoComplete="off"
              value={apiKey}
              placeholder={info?.has_key ? info.key_hint : "尚未保存"}
              onChange={(event) => setApiKey(event.target.value)}
            />
            <small>已保存时可以留空，只更新地址或模型名。测试连接会使用刚输入的密钥；留空则使用已保存的密钥。</small>
          </label>
          <div className="actions">
            <button className="btn btn-primary" type="submit">
              {pending === "save" ? "正在保存…" : "保存密钥"}
            </button>
            <button className="btn btn-ghost" type="button" onClick={() => void test()}>
              {pending === "test" ? "正在测试…" : "测试连接"}
            </button>
            <button className="btn btn-danger" type="button" onClick={() => void clear()} disabled={!info?.has_key && !confirmClear}>
              {pending === "clear" ? "正在清除…" : "清除密钥"}
            </button>
          </div>
        </fieldset>
      </form>
    </div>
  );
}
