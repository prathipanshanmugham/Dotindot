// Stages, payments and extra work: words and small parts shared by the team's card, the client's page and the client login (backend: stages.py).
import { fmtDate, Pill } from "@/components/kit";
import { STATUS_LABEL, STATUS_TONE } from "@/pages/finance/billing/billingKit";
import { rupees } from "@/lib/revenue";

export const day = (iso) => fmtDate(iso, { day: "numeric", month: "short" });

export const STATE = {
  planned: ["Not asked yet", "gray"], asked: ["Waiting for the client", "amber"], changes: ["Changes wanted", "red"], approved: ["Approved", "green"], done: ["Done", "green"],
};
export const EXTRA_STATE = {
  requested: ["Needs a price", "orange"], draft: ["Not sent yet", "gray"], asked: ["Waiting for the client", "amber"], approved: ["Yes", "green"], declined: ["No", "red"], withdrawn: ["Taken back", "gray"],
};
export const BillPill = ({ bill }) => (bill ? <Pill tone={STATUS_TONE[bill.status]}>{bill.number} {STATUS_LABEL[bill.status].toLowerCase()}</Pill> : null);

/** Ready-made payment plans: [name, what it means, [[stage, share of the value, client approves it]]]. The first stage of each is the advance. */
export const PLANS = [
  ["40 / 30 / 30", "Advance, design, go live", [["Advance", 40, false], ["Design", 30, true], ["Go live", 30, true]]],
  ["50 / 50", "Half to start, half at the end", [["Advance", 50, false], ["Go live", 50, true]]],
  ["25 each", "Four equal payments", [["Advance", 25, false], ["Design", 25, true], ["First version", 25, true], ["Go live", 25, true]]],
  ["All at the end", "One bill at go live", [["Go live", 100, true]]],
];

/** Shares of a value in whole rupees that add up to it exactly: the last stage takes the rest. */
export const split = (value, shares) => {
  const all = Math.round(Number(value) || 0);
  let left = all;
  return shares.map((s, i) => {
    const part = i === shares.length - 1 ? left : Math.round((all * s) / 100);
    left -= part;
    return Math.max(0, part);
  });
};

export const price = (amount, gst) => `${rupees(amount)}${gst ? " + GST" : ""}`;
