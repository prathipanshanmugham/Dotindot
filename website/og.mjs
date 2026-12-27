// Dev-only: renders a 1200×630 share image per page into assets/og/ (and assets/og.png for the home page).
// Needs Playwright. Usage: node og.mjs && node build.mjs
// Without Node Playwright: node og.mjs --html <dir> writes each card as <dir>/<key>.html, to screenshot at 1200×630 with any browser.
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
import { stages, services, solutions, insights, markets } from "./src/content.mjs";

const ROOT = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const font = readFileSync(join(ROOT, "assets/fonts/archivo.woff2")).toString("base64");
const wm = readFileSync(join(ROOT, "assets/wordmark-color.svg"), "utf8");

// [file, title, line below, parts of the line that are lit (all when left out)]
const cards = [
  ["home", "An AI-first marketing and technology company", "From the first click to the final invoice. Working since 2020"],
  ["services", "What we do", "From the first click to the final invoice, from one team"],
  ["ai-first", "What AI-first means", "What AI does, what people do, and what is never left to AI"],
  ...services.map((s) => [`services-${s.slug}`, s.name, s.promise.length < 100 ? s.promise : s.short, [s.group]]),
  ["solutions", "Solutions", "ERP systems, online stores, customer logins and AI assistants"],
  ...solutions.map((x) => [`solutions-${x.slug}`, x.title, x.lead.length < 118 ? x.lead : `For ${x.industry[0].toLowerCase()}${x.industry.slice(1)}`, [x.group]]),
  ["why-dotindot", "Why dotindot", "Six reasons, each with something you can check"],
  ["process", "How we work", "Audit, plan, build, grow"],
  ["about", "About dotindot", "AI-first marketing and technology company, working since 2020"],
  ["contact", "Contact", "A specialist replies within one working day"],
  ["free-audit", "Free audit", "Website, visibility, social media and ads: a written report and a call"],
  ["markets", "Markets", "Your working hours, your currency, your market's rules"],
  ...markets.map((m) => [`markets-${m.slug}`, `For companies in ${m.name}`, `In your working hours, invoiced in ${m.cur}`]),
  ["insights", "Insights", "Practical advice on advertising, search, AI and websites"],
  ...insights.map((a) => [`insights-${a.slug}`, a.title, `${a.minutes} minute${a.minutes > 1 ? "s" : ""} to read`]),
  ["speed-test", "Website speed test", "Free, with Google PageSpeed Insights"],
  ["growth-score", "Marketing health check", "Six questions, one score out of 100"],
  ["careers", "Careers", "Marketing, software and AI in one team"],
];
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const page = (t, sub, on = stages.map((s) => s.key)) => `<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:A;src:url(data:font/woff2;base64,${font}) format("woff2");font-weight:400 700;font-stretch:100% 118%}
*{box-sizing:border-box;margin:0}
body{position:relative;width:1200px;height:630px;overflow:hidden;background:#fff;font-family:A,sans-serif;color:#10203a}
.wm{position:absolute;left:72px;top:62px;width:214px}.wm svg{display:block;width:100%;height:auto}
.txt{position:absolute;left:72px;top:${t.length > 44 ? 158 : 176}px;width:1040px}
h1{font-weight:600;font-stretch:114%;font-size:${t.length > 60 ? 56 : t.length > 25 ? 70 : t.length > 20 ? 74 : 86}px;line-height:1.06;letter-spacing:-.024em;text-wrap:balance}
p{margin-top:22px;max-width:980px;font-size:29px;line-height:1.35;color:#3a4861}
ol{position:absolute;left:72px;right:0;bottom:70px;display:grid;grid-template-columns:repeat(4,1fr);padding:0;list-style:none}
ol::before{content:"";position:absolute;left:8px;top:15px;width:75%;height:3px;background:${on.length === stages.length ? "#fe7b1b" : "#d9e0ea"}}
li{position:relative;font-size:27px;color:#5b6982}
i{display:block;position:relative;width:33px;height:33px;margin-bottom:16px;border:3px solid #8b98ae;border-radius:50%;background:#fff}
li.on{color:#10203a;font-weight:600}li.on i{border-color:#fe7b1b}li.on i::after{content:"";position:absolute;inset:0;margin:auto;width:13px;height:13px;border-radius:50%;background:#fe7b1b}
</style></head><body><span class="wm">${wm}</span><div class="txt"><h1>${esc(t)}</h1><p>${esc(sub)}</p></div>
<ol>${stages.map((s) => `<li class="${on.includes(s.key) ? "on" : ""}"><i></i>${esc(s.brief)}</li>`).join("")}</ol></body></html>`;

const htmlAt = process.argv.indexOf("--html");
if (htmlAt > 0) {
  const dir = process.argv[htmlAt + 1]; mkdirSync(dir, { recursive: true });
  for (const [key, ...rest] of cards) writeFileSync(join(dir, `${key}.html`), page(...rest));
  console.log(`wrote ${cards.length} share cards as HTML → ${dir}`); process.exit(0);
}
mkdirSync(join(ROOT, "assets/og"), { recursive: true });
const { chromium } = require("playwright");
const b = await chromium.launch(); const pg = await b.newPage({ viewport: { width: 1200, height: 630 } });
for (const [key, ...rest] of cards) {
  await pg.setContent(page(...rest)); await pg.waitForTimeout(80);
  await pg.screenshot({ path: join(ROOT, `assets/og/${key}.jpg`), type: "jpeg", quality: 88 });
  if (key === "home") await pg.screenshot({ path: join(ROOT, "assets/og.png"), type: "png" });
}
await b.close();
console.log(`rendered ${cards.length} share images → assets/og/`);
