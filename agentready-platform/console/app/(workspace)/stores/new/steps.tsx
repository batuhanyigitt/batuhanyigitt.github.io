import { msg } from "@/lib/i18n";
import { getT } from "@/lib/locale";

const STEPS = [msg("Choose"), msg("Name it"), msg("Connect"), msg("Ready")];

/** Where the person is on the way to a working store. */
export async function StoreSteps({ at }: { at: number }) {
  const t = await getT();
  return <ol className="progress" aria-label={t("Steps to add a store")}>{STEPS.map((step, index) => <li key={step} className={index + 1 < at ? "done" : undefined}
    aria-current={index + 1 === at ? "step" : undefined}><span aria-hidden="true">{index + 1 < at ? "✓" : index + 1}</span>{t(step)}</li>)}</ol>;
}
