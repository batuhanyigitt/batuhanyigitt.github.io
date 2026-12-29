import Link from "next/link";
import { NoStore, PageHead, Problem } from "@/components/blocks";
import { attempt, GatewayError, workspace } from "@/lib/gateway";
import { msg } from "@/lib/i18n";
import { getT, titled } from "@/lib/locale";
import { AddPerson, Team, type Person } from "./forms";

export const generateMetadata = () => titled(msg("People"));

export default async function PeoplePage() {
  const t = await getT();
  const { me, store } = await workspace();
  if (!store) return <NoStore />;
  const organization = me.organizations.find(org => org.id === store.organization_id);
  const head = <><PageHead title={t("People")}
    lead={t("Everyone here sees all stores of {organization}. The role decides what they can open.", { organization: organization?.name ?? store.name })} /></>;
  const data = await attempt<{ people: Person[] }>(`/organizations/${store.organization_id}/people`);
  if (data instanceof GatewayError) return <>{head}<Problem error={data} /></>;
  return <>{head}<div className="stack" key={store.organization_id}>
    <section aria-labelledby="team-h"><h2 id="team-h">{t("Team")}</h2>
      <Team organization={store.organization_id} people={data.people} me={me.user.id} />
      <p style={{ marginTop: 12 }}><Link href="/account">{t("Change your own password")}</Link></p></section>
    <section className="card stack" aria-labelledby="new-h"><h2 id="new-h">{t("Add a person")}</h2>
      <AddPerson organization={store.organization_id} />
      <ul className="steps">
        <li><strong>{t("Support agent")}</strong>: {t("answers customers, sees no orders and no money.")}</li>
        <li><strong>{t("Operator")}</strong>: {t("also decides on orders and edits the shop rules, sees no profit.")}</li>
        <li><strong>{t("Owner")}</strong>: {t("sees and changes everything, also this page.")}</li>
      </ul></section>
  </div></>;
}
