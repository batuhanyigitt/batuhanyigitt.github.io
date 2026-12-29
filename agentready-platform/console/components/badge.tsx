export function Badge({ tone, children }: { tone?: "good" | "warn" | "bad"; children: React.ReactNode }) {
  return <span className={tone ? `badge ${tone}` : "badge"}>{children}</span>;
}
