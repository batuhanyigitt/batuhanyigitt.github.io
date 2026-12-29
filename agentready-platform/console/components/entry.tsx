import { LanguageSwitcher } from "@/components/i18n";

/** The card that every page before sign-in is made of. */
export function Entry({ title, lead, children }: { title: string; lead?: string; children: React.ReactNode }) {
  return (
    <main className="signin">
      <div className="card">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">↗</span> AgentReady
        </span>
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
        {children}
        <LanguageSwitcher />
      </div>
    </main>
  );
}
