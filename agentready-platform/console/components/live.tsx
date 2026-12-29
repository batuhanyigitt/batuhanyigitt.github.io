"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useT } from "@/components/i18n";
import type { AreaId } from "@/lib/areas";
import type { Pulse } from "@/lib/gateway";

type Toast = { id: string; text: string; href: string; area: AreaId };
const EVERY = 4000;

/** Follows the shop: a new order, a message or a change in WooCommerce shows up on the open page by itself. */
export function useLive(store: number | null, first: Pulse | null) {
  const t = useT();
  const router = useRouter();
  const [pulse, setPulse] = useState(first);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const following = store !== null && first !== null;
  useEffect(() => {
    if (!following) return;
    let last = first, asking = false;
    const tick = async () => {
      if (document.hidden || asking) return;
      asking = true;
      try {
        const answer = await fetch(`/pulse?store=${store}`, { cache: "no-store" });
        if (!answer.ok) return;
        const next = (await answer.json()) as Pulse;
        if (next.stamp === last.stamp) return;
        const news: Toast[] = [];
        if (next.newest_order !== null && next.newest_order > (last.newest_order ?? 0)) news.push({ id: `order-${next.newest_order}`, area: "orders",
          text: next.reviews > last.reviews ? t("New order #{order_id}. It waits for your decision.", { order_id: next.newest_order }) : t("New order #{order_id}", { order_id: next.newest_order }),
          href: `/orders/${next.newest_order}` });
        else if (next.reviews > last.reviews) news.push({ id: `review-${next.stamp}`, area: "orders", text: t("An order waits for your decision."), href: "/reviews" });
        if (next.messages > last.messages) news.push({ id: `message-${next.stamp}`, area: "ai", text: t("A customer wrote to you."), href: "/messages" });
        last = next;
        setPulse(next);
        setToasts((shown) => [...shown, ...news].slice(-3));
        router.refresh();
      } catch { /* the next try is in a few seconds */ } finally { asking = false; }
    };
    const timer = setInterval(tick, EVERY);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `first` is only the start; the loop keeps its own state
  }, [store, following, router, t]);
  return { pulse, toasts, close: (id: string) => setToasts((shown) => shown.filter((toast) => toast.id !== id)) };
}

function Card({ toast, onClose }: { toast: Toast; onClose: (id: string) => void }) {
  const t = useT();
  useEffect(() => {
    const timer = setTimeout(() => onClose(toast.id), 9000);
    return () => clearTimeout(timer);
  }, [toast.id]); // eslint-disable-line react-hooks/exhaustive-deps -- one timer for each message
  return <li className="toast" data-area={toast.area}><span>{toast.text}</span><Link href={toast.href} onClick={() => onClose(toast.id)}>{t("Open")}</Link>
    <button type="button" aria-label={t("Close")} onClick={() => onClose(toast.id)}>×</button></li>;
}

export function Toasts({ items, onClose }: { items: Toast[]; onClose: (id: string) => void }) {
  return <ul className="toasts no-print" role="status">{items.map((toast) => <Card key={toast.id} toast={toast} onClose={onClose} />)}</ul>;
}
