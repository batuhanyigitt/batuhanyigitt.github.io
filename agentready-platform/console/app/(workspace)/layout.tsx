import { cookies } from "next/headers";
import { PlanGate } from "@/components/plan-gate";
import { Shell } from "@/components/shell";
import { areasOf } from "@/lib/areas";
import { pulseOf, workspace } from "@/lib/gateway";
import { daysLeft } from "@/lib/plans";

export default async function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const { me, store, stores } = await workspace();
  const plan = me.organizations.find((org) => org.id === store?.organization_id)?.plan;
  // eslint-disable-next-line react-hooks/purity -- rendered once per request on the server
  const days = plan?.until ? daysLeft(plan.until, Date.now()) : null;
  const names = new Map(me.organizations.map((org) => [org.id, org.name]));
  const options = stores.map((item) => ({ id: item.id, name: item.name, organization: names.get(item.organization_id) ?? "" }))
    .sort((a, b) => a.organization.localeCompare(b.organization) || a.name.localeCompare(b.name));
  return <Shell areas={areasOf(me, store)} stores={options} current={store?.id ?? null} canAdd={me.organizations.some((org) => org.role === "owner")}
    user={me.user.name} theme={(await cookies()).get("ar_theme")?.value === "dark" ? "dark" : "light"} pulse={await pulseOf(store)}>
    <PlanGate state={plan?.state ?? "none"} owner={store?.role === "owner"} days={days}>{children}</PlanGate>
  </Shell>;
}
