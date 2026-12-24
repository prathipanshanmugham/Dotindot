// The day on the person's own clock. toISOString() alone is UTC, which in India is still yesterday until 5:30 in the morning,
// and turns "midnight on the 1st" into the last day of the month before.
export const localISO = (d = new Date()) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
export const thisMonth = () => localISO().slice(0, 7);

// ── Date boxes while someone types (components/ui/input.jsx) ──
const year = (v) => Number(String(v || "").split("-")[0]);

/** A year still being typed (0002, 0020, 0202). Blank isn't half-typed: it clears the box. */
export const isHalfTyped = (v) => !!v && year(v) < 1900;

/** "0026-12-31" → "2026-12-31". Anything else half-typed can't be guessed: null. */
export const wholeYear = (v) => {
  const y = year(v);
  return y > 0 && y < 100 ? `${2000 + y}${String(v).slice(String(v).indexOf("-"))}` : null;
};

/** Without a limit some browsers let people type a five or six-digit year. */
export const lastDay = (type) => ({ date: "2100-12-31", month: "2100-12", "datetime-local": "2100-12-31T23:59" }[type]);
