"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { useT } from "@/components/i18n";
import { AreaIcon } from "@/components/icons";
import type { Area } from "@/lib/areas";

const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").replaceAll("ł", "l").toLowerCase();

/** Finds a feature by any word of its name or its description. Opens with / or Ctrl/⌘ K from every page. */
export function Finder({ areas, onOpen }: { areas: Area[]; onOpen: () => void }) {
  const t = useT();
  const router = useRouter();
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const words = plain(text).split(/\s+/).filter(Boolean);
  const found = areas.flatMap((area) => area.pages.map((page) => ({ area, page, label: t(page.label), about: t(page.text) })))
    .filter(({ area, label, about }) => words.every((word) => plain(`${label} ${about} ${t(area.label)}`).includes(word)))
    .sort((a, b) => Number(words.length > 0 && plain(b.label).includes(words[0])) - Number(words.length > 0 && plain(a.label).includes(words[0])));

  const open = () => { setText(""); setAt(0); dialog.current?.showModal(); };
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLElement && (event.target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName));
      if ((event.key === "k" && (event.metaKey || event.ctrlKey)) || (event.key === "/" && !typing)) { event.preventDefault(); open(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const go = (href: string) => { dialog.current?.close(); onOpen(); router.push(href); };
  const move = (next: number) => { setAt(next); list.current?.children[next]?.scrollIntoView({ block: "nearest" }); };

  return <>
    <button type="button" className="find" onClick={open}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M17 10.500a6.500 6.500 0 1 1-13 0 6.500 6.500 0 0 1 13 0ZM15.500 15.500 20 20" /></svg>
      {t("Find a feature")}<kbd>/</kbd></button>
    <dialog ref={dialog} className="finder" aria-label={t("Find a feature")} onClick={(event) => { if (event.target === dialog.current) dialog.current.close(); }}>
      <input type="text" role="combobox" aria-expanded="true" aria-controls={`${id}-list`} aria-activedescendant={found[at] ? `${id}-${at}` : undefined} autoFocus
        aria-label={t("Find a feature")} placeholder={t("Discount, stock, messages, costs…")} value={text} onChange={(event) => { setText(event.target.value); setAt(0); }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" && at < found.length - 1) { event.preventDefault(); move(at + 1); }
          if (event.key === "ArrowUp" && at > 0) { event.preventDefault(); move(at - 1); }
          if (event.key === "Enter" && found[at]) { event.preventDefault(); go(found[at].page.href); } // i18n-ignore: the name of a key
        }} />
      <ul ref={list} id={`${id}-list`} role="listbox" aria-label={t("Features")}>
        {found.map(({ area, page, label, about }, index) => <li key={page.href} id={`${id}-${index}`} role="option" aria-selected={index === at} data-area={area.id}
          onMouseMove={() => { if (index !== at) setAt(index); }} onClick={() => go(page.href)}>
          <span className="chip"><AreaIcon id={area.id} /></span><span><strong>{label}</strong><small>{about}</small></span><em>{t(area.label)}</em></li>)}
        {!found.length && <li className="none">{t("Nothing has this name. Try another word.")}</li>}
      </ul>
    </dialog>
  </>;
}
