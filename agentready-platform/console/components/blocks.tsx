import Link from "next/link";
import { ExampleShop } from "@/components/example";
import { AreaName, AreaTabs } from "@/components/shell";
import { workspace, type GatewayError } from "@/lib/gateway";
import { getT } from "@/lib/locale";

/** The coloured top of every page: where you are, what the page does, and the other pages of the same part. */
export function PageHead({ title, lead, back, children }: { title: string; lead?: string; back?: { href: string; label: string }; children?: React.ReactNode }) {
  return (
    <header className="page-head">
      {back ? <Link className="back" href={back.href}>{back.label}</Link> : <AreaName />}
      <div className="page-title">
        <div><h1>{title}</h1>{lead && <p className="lead">{lead}</p>}</div>
        {children && <div className="page-actions">{children}</div>}
      </div>
      <AreaTabs />
    </header>
  );
}

/** A module error shown in place, with the one thing the person can do about it. */
export async function Problem({ error }: { error: GatewayError }) {
  const t = await getT();
  if (error.code === "not_connected") {
    return (
      <div className="card">
        <h2>{t("Not connected yet")}</h2>
        <p className="muted">{t(error.message)}</p>
        <p className="muted small" style={{ marginTop: 8 }}>
          {t("The person who runs the platform connects a module to a store.")} <code>docs/platform.md</code>
        </p>
      </div>
    );
  }
  if (error.status === 403) {
    return <p className="note">{t("Your role in this store cannot open this page.")}{" "}<Link href="/">{t("Back to the overview")}</Link></p>;
  }
  return <p className="alert" role="alert">{t(error.message)}</p>;
}

export async function NoStore() {
  const t = await getT();
  const { me } = await workspace();
  const owned = me.organizations.find((org) => org.role === "owner");
  if (owned) return (<>
    <ExampleShop organization={owned.id} />
    <div className="card stack" style={{ marginTop: 16 }}>
      <h2>{t("No store yet")}</h2>
      <p>{t("Add a test shop to try things out, or your WooCommerce shop.")}</p>
      <div className="row"><Link className="button" href="/stores/new">{t("Add a store")}</Link></div>
    </div>
  </>);
  return (
    <div className="card">
      <h2>{t("No store yet")}</h2>
      <p className="muted">{t("You are not a member of an organization with a store. Ask an owner to add you.")}</p>
    </div>
  );
}

export { Badge } from "@/components/badge";

export async function Filters({ items, current }: { items: { href: string; label: string; value: string | null }[];
  current: string | null }) {
  const t = await getT();
  return (
    <nav className="filters" aria-label={t("Filter")}>
      {items.map((item) => (
        <Link key={item.href} href={item.href} aria-current={item.value === current ? "page" : undefined}>
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
