import type { AreaId } from "@/lib/areas";

/** One drawing for each part of the panel. The parts with a class move for a moment when the page opens or the mouse is on it. */
const DRAWINGS: Record<AreaId | "home" | "message", React.ReactNode> = {
  home: <path d="M4 11 12 4l8 7v9h-5v-6H9v6H4z" />,
  orders: <><path className="lid" d="M4 8 12 4l8 4-8 4z" /><path d="M4 8v8l8 4 8-4V8M12 12v8" /></>,
  message: <><path d="M4 5h16v11H10l-5 4v-4H4z" /><path className="spark" d="M8 10.500h8" /></>,
  money: <><path d="M4 20h16" /><path className="bar one" d="M7 16v-4" /><path className="bar two" d="M12 16V8" /><path className="bar three" d="M17 16V4" /></>,
  books: <><path d="M6 4h12v16l-3-2-3 2-3-2-3 2z" /><path className="bar two" d="M9 9h6" /><path className="bar three" d="M9 13h4" /></>,
  sell: <g className="tag"><path d="M12 4h8v8l-8 8-8-8z" /><path d="M16 8h.01" /></g>,
  check: <><path d="M9 4h6M10 4v5l-5 9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2l-5-9V4" /><path className="bubble-up" d="M10 16h.01" /><path className="bubble-up two" d="M14 14h.01" /></>,
  ai: <><path className="spark" d="m11 4 2 5 5 2-5 2-2 5-2-5-5-2 5-2z" /><path className="spark two" d="M18 16v4M16 18h4" /></>,
  settings: <><path d="M4 8h9M17 8h3M4 16h3M11 16h9" /><circle className="knob" cx="15" cy="8" r="2" /><circle className="knob two" cx="9" cy="16" r="2" /></>,
};

export function AreaIcon({ id }: { id: AreaId | "home" | "message" }) {
  return <svg className="area-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"
    aria-hidden="true">{DRAWINGS[id]}</svg>;
}
