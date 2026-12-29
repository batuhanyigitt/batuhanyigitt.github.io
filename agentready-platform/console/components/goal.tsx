import type { Translate } from "@/lib/i18n";

export type Month = { first: string; day: number; days: number; days_left: number; orders: number; revenue: number; profit: number;
  goal: number | null; percent: number | null; expected: number | null; needed_per_day: number | null };

/** This month against the goal. The mark shows where the shop should be today. */
export function GoalProgress({ month, t }: { month: Month; t: Translate }) {
  const goal = month.goal ?? 0;
  const reached = month.profit >= goal;
  return <div className="stack">
    <p><strong className="big">{t.money(month.profit)}</strong> {t("of {goal}", { goal: t.money(goal) })} · {t("{percent}% of the goal", { percent: month.percent })}</p>
    <div className="meter" role="img" aria-label={t("{percent}% of the goal", { percent: month.percent })}>
      <span style={{ width: `${Math.min(100, month.percent ?? 0)}%` }} />
      {month.days_left > 0 && <i style={{ left: `${(month.day / month.days) * 100}%` }} />}
    </div>
    <p className="muted">{reached ? t("The goal of this month is reached.")
      : month.needed_per_day === null ? t("The month ends today.")
        : t("You need {amount} a day for the {days} days left. The mark shows where you should be today.", { amount: t.money(month.needed_per_day), days: month.days_left })}</p>
  </div>;
}
