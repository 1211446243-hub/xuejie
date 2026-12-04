import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api";
import { useAuth } from "../auth";
import { formatWhen } from "../format";
import type { StoreInfo } from "../types";
import { Notice } from "../ui";

export function StorePage() {
  const { me, refresh } = useAuth();
  const [store, setStore] = useState<StoreInfo | null>(null);
  const [message, setMessage] = useState("");
  const [kind, setKind] = useState<"ok" | "error" | "info">("info");
  const [pending, setPending] = useState("");

  const load = () => api<StoreInfo>("/api/store").then(setStore);

  useEffect(() => {
    load().catch((err: unknown) => {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "商店没有加载出来。");
    });
  }, []);

  const buy = async (planId: string) => {
    setPending(planId);
    setMessage("");
    try {
      const result = await api<{ detail: string; remaining: number; plan_name: string }>("/api/store/simulate", {
        method: "POST",
        body: JSON.stringify({ plan_id: planId }),
      });
      setKind("ok");
      setMessage(`${result.detail} 当前剩余 ${result.remaining} 次。`);
      await load();
      await refresh();
    } catch (err) {
      setKind("error");
      setMessage(err instanceof ApiError ? err.message : "模拟购买没有完成。");
    } finally {
      setPending("");
    }
  };

  return (
    <div className="page">
      <p className="eyebrow">额度 · 仅本机模拟</p>
      <h1>商店</h1>
      <p className="lead">
        正式环境将在付款成功后自动开通额度，不必再填写密钥。第一期是本机模拟，点击下方按钮不会产生真实扣款，也不会接入微信支付或支付宝。
      </p>
      {store && !store.platform_configured ? <Notice kind="info">{store.platform_message}</Notice> : null}
      {store ? <p className="hint">当前账号剩余模拟额度：{store.remaining} 次。成功出题计 1 次；含简答题且完成模型评分时再计 1 次。</p> : null}
      {message ? <Notice kind={kind}>{message}</Notice> : null}
      <div className="plans">
        {(store?.plans ?? []).map((plan) => (
          <article key={plan.id} className="plan">
            <p className="eyebrow">{plan.summary}</p>
            <h2>{plan.name}</h2>
            <p>{plan.description}</p>
            <button className="btn btn-primary" type="button" disabled={pending !== "" || !store?.platform_configured} onClick={() => void buy(plan.id)}>
              {pending === plan.id ? "正在开通…" : "模拟购买成功"}
            </button>
            {!store?.platform_configured ? <p className="hint">尚未配置本机平台接口，不能完成模拟开通。</p> : <p className="hint">仅本机测试用，界面上的这次点击是模拟。</p>}
          </article>
        ))}
      </div>
      {store && store.orders.length > 0 ? (
        <section>
          <h2>本机模拟记录</h2>
          <ul className="record-list">
            {store.orders.map((order) => (
              <li key={order.id}>
                <div>
                  <strong>{order.plan_name}</strong>
                  <span>
                    {formatWhen(order.created_at)} · +{order.credits} 次
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <p className="actions">
        {me?.role === "examinee" ? (
          <Link className="btn btn-ghost" to="/papers">
            去做已有套卷
          </Link>
        ) : (
          <>
            <Link className="btn btn-ghost" to="/practice">
              出几道练习
            </Link>
            <Link className="btn btn-ghost" to="/papers/new">
              出一套正式卷
            </Link>
          </>
        )}
        <Link className="btn btn-ghost" to="/settings">
          改填自己的密钥
        </Link>
      </p>
    </div>
  );
}
