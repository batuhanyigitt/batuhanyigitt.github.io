"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState, ViewTransition } from "react";
import { signOut } from "@/app/actions";
import { Finder } from "@/components/finder";
import { LanguageSwitcher, useT } from "@/components/i18n";
import { AreaIcon } from "@/components/icons";
import { Toasts, useLive } from "@/components/live";
import { StoreSwitcher, type StoreOption } from "@/components/store-switcher";
import { ThemeSwitch, type Theme } from "@/components/theme";
import { here, type Area, type PageLink } from "@/lib/areas";
import type { Pulse } from "@/lib/gateway";

type Counts = { reviews: number; messages: number };
const Panel = createContext<{ areas: Area[]; counts: Counts }>({ areas: [], counts: { reviews: 0, messages: 0 } });

/** The part of the panel and the page that are open now. */
function useHere() {
  const { areas } = useContext(Panel);
  return here(areas, usePathname(), useSearchParams().get("view"));
}

function Number({ page }: { page: PageLink }) {
  const { counts } = useContext(Panel);
  const t = useT();
  const count = page.count ? counts[page.count] : 0;
  return count > 0 && <span className="count" key={count}>{count > 99 ? "99+" : count}
    <span className="unseen"> {page.count === "messages" ? t("wait for an answer") : t("wait for a decision")}</span></span>;
}

export function Shell({ areas, stores, current, canAdd, user, theme, pulse, children }: { areas: Area[]; stores: StoreOption[]; current: number | null;
  canAdd: boolean; user: string; theme: Theme; pulse: Pulse | null; children: React.ReactNode }) {
  const t = useT();
  const path = usePathname();
  const view = useSearchParams().get("view");
  const live = useLive(current, pulse);
  const [shown, show] = useState(false); // on a phone the menu is closed until it is asked for
  const now = here(areas, path, view);
  const counts = { reviews: live.pulse?.reviews ?? 0, messages: live.pulse?.messages ?? 0 };
  const waiting = counts.reviews + counts.messages;
  const close = () => show(false);
  return <Panel value={{ areas, counts }}>
    <div className="shell" data-area={now?.area.id ?? "home"}>
      <aside className="rail">
        <div className="rail-top">
          <Link className="brand" href="/" onClick={close}><span className="brand-mark" aria-hidden="true">↗</span> AgentReady</Link>
          <button type="button" className="menu-button" aria-expanded={shown} aria-controls="menu" onClick={() => show(!shown)}>
            <span aria-hidden="true">☰</span> {t("Menu")}{waiting > 0 && <span className="count">{waiting > 99 ? "99+" : waiting}</span>}</button>
        </div>
        <div id="menu" className={shown ? "rail-body shown" : "rail-body"}>
          <div className="store-box">
            {current !== null && <StoreSwitcher key={current} stores={stores} current={current} />}
            {canAdd && <Link className="add-store" href="/stores/new" onClick={close}><span aria-hidden="true">+</span> {t("Add a store")}</Link>}
          </div>
          <Finder areas={areas} onOpen={close} />
          <nav aria-label={t("Workspace")}>
            <Link className="area-link" data-area="home" href="/" aria-current={path === "/" ? "page" : undefined} onClick={close}>
              <span className="chip"><AreaIcon id="home" /></span><span className="area-text"><strong>{t("Home")}</strong><small>{t("Today, and every feature")}</small></span></Link>
            {areas.map((area) => {
              const open = now?.area.id === area.id;
              return <div key={area.id} className={open ? "area open" : "area"} data-area={area.id}>
                <Link className="area-link" href={area.pages[0].href} aria-expanded={open} onClick={close}>
                  <span className="chip"><AreaIcon id={area.id} /></span>
                  <span className="area-text"><strong>{t(area.label)}</strong>
                    {!open && <small>{area.pages.map((page) => t(page.label)).join(", ")}</small>}</span>
                  {!open && area.id === "orders" && waiting > 0 && <span className="count" key={waiting}>{waiting > 99 ? "99+" : waiting}<span className="unseen"> {t("wait for you")}</span></span>}
                </Link>
                {open && <div className="pages">{area.pages.map((page) => <Link key={page.href} href={page.href} onClick={close}
                  aria-current={now?.page.href === page.href ? "page" : undefined}>{t(page.label)}<Number page={page} /></Link>)}</div>}
              </div>;
            })}
          </nav>
          <div className="who">
            <Link href="/account" onClick={close}><strong>{user}</strong></Link>
            <ThemeSwitch first={theme} />
            <LanguageSwitcher />
            <form action={signOut}><button className="link-button" type="submit">{t("Sign out")}</button></form>
          </div>
        </div>
      </aside>
      <main className="main"><ViewTransition key={path} enter="page-in" exit="page-out" default="none"><div className="page">{children}</div></ViewTransition></main>
      <Toasts items={live.toasts} onClose={live.close} />
    </div>
  </Panel>;
}

/** The part of the panel above the title of a page. */
export function AreaName() {
  const t = useT();
  const now = useHere();
  return now && <p className="area-name"><AreaIcon id={now.area.id} />{t(now.area.label)}</p>;
}

/** The other pages of this part, like the dividers of a folder. */
export function AreaTabs() {
  const t = useT();
  const now = useHere();
  const bar = useRef<HTMLElement>(null);
  const open = now?.page.href;
  useEffect(() => { // on a phone the open divider can be outside the screen
    const tab = bar.current?.querySelector<HTMLElement>('[aria-current="page"]');
    if (bar.current && tab) bar.current.scrollLeft = tab.offsetLeft - 40;
  }, [open]);
  if (!now || now.area.pages.length < 2) return null;
  return <nav ref={bar} className="tabs no-print" aria-label={t("Pages in this section")}>
    {now.area.pages.map((page) => <Link key={page.href} href={page.href} aria-current={page.href === now.page.href ? "page" : undefined}>
      {t(page.label)}<Number page={page} /></Link>)}
  </nav>;
}

/** Every feature with one sentence, sorted by the part of the panel that it lives in. */
export function FeatureMap() {
  const t = useT();
  const { areas } = useContext(Panel);
  return <div className="map">{areas.map((area) => <section key={area.id} className="folder" data-area={area.id} aria-labelledby={`area-${area.id}`}>
    <h3 id={`area-${area.id}`}><AreaIcon id={area.id} />{t(area.label)}</h3>
    <ul>{area.pages.map((page) => <li key={page.href}><Link href={page.href}><strong>{t(page.label)}<Number page={page} /></strong><span>{t(page.text)}</span></Link></li>)}</ul>
  </section>)}</div>;
}
