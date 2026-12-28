// dotindot.in static site builder — `node build.mjs` → dist/. No framework. PREVIEW=1 builds relative links for a preview host.
// The copy is in src/content.mjs and src/solutions.json, the look in src/styles.css, the example screens in src/screens.mjs (.css), the photographs in src/photos.json, the script in src/site.js.
import { readFileSync, writeFileSync, mkdirSync, readdirSync, rmSync, cpSync, existsSync } from "node:fs";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { stages, services, solutions as SOLUTIONS0, technology, built, industries, needs, glossary, steps, values, reasons, compare, terms, monthly, never, roles, faqs as FAQS0, insights as INSIGHTS0, careers, tools, markets, quiz, seoTitles, showcase, pairs, solPairs, photoOf, industryPhotos,
  aiSteps, aiWork, aiMeans, demos, aiKinds, botChoice, aiRuns, aiTeams, aiTrace, aiSee, aiNever, aiData, aiStart, aiFaqs } from "./src/content.mjs";
import { screens } from "./src/screens.mjs";

const ROOT = dirname(fileURLToPath(import.meta.url));
const C = JSON.parse(readFileSync(join(ROOT, "site.config.json"), "utf8"));
if (process.env.INTAKE_URL) C.leadIntakeUrl = process.env.INTAKE_URL; // for local end-to-end tests
// What the website editor (employee app → Website) publishes overrides site.config.json: solutions, testimonials,
// team, key numbers and contact details. The backend writes this file, then rebuilds.
const CONTENT_FILE = process.env.CONTENT_FILE || join(ROOT, "content.json");
let X = {};
if (existsSync(CONTENT_FILE)) {
  try {
    X = JSON.parse(readFileSync(CONTENT_FILE, "utf8"));
    for (const k of ["testimonials", "team", "proof"]) if (Array.isArray(X[k])) C[k] = X[k];
    for (const k of ["email", "phone", "phoneDisplay", "whatsapp"]) if (typeof X[k] === "string") C[k] = X[k];
    C.phoneDisplay = String(C.phoneDisplay || "").trim().replace(/^\+91\s?(\d{5})(\d{5})$/, "+91 $1 $2");      // typed in one go: 98765 43210 is easier to read
    if (X.social && typeof X.social === "object") C.social = X.social;  // a list from the website editor, or the older {platform: url}
  } catch (e) { X = {}; console.warn("content.json ignored:", e.message); }
}
// social profiles in the editor's order: [{platform, url, name}]
const SOCIAL_NAMES = { instagram: "Instagram", facebook: "Facebook", youtube: "YouTube", linkedin: "LinkedIn", x: "X" };
const SOCIALS = (Array.isArray(C.social) ? C.social : Object.keys(SOCIAL_NAMES).map((platform) => ({ platform, url: (C.social || {})[platform] })))
  .filter((s) => s && s.platform && /^https:\/\/\S+$/.test(s.url || ""))
  .map((s) => ({ platform: s.platform, url: s.url, name: s.name || SOCIAL_NAMES[s.platform] || "Profile" }));
// offices, certifications, articles, SEO, legal pages and the chat assistant — also from the editor
const locations = (X.locations || C.locations || []).filter((l) => l && l.name && l.address);
const certs = (X.certifications || C.certifications || []).filter((c) => c && c.name);
const SEO = X.seo || {};
C.verify = { ...(C.verify || {}), ...(SEO.google ? { google: SEO.google } : {}), ...(SEO.bing ? { bing: SEO.bing } : {}) };
if (SEO.ga4) C.ga4 = SEO.ga4;
const PG = X.pages || {};
const PAGES0 = JSON.parse(readFileSync(join(ROOT, "src/pages.json"), "utf8"));
const CHAT = X.chat || { enabled: true, name: "Dot", greeting: "" };
const readMins = (body) => Math.max(1, Math.round(String(Array.isArray(body) ? body.join(" ") : body || "").split(/\s+/).filter(Boolean).length / 220));
const insights = (Array.isArray(X.insights) ? X.insights : INSIGHTS0).filter((a) => a && a.slug && a.title)
  .map((a) => ({ ...a, minutes: readMins(a.body) })).sort((a, b) => String(b.date).localeCompare(String(a.date)));
const CURS = [...new Set(["INR", "USD", ...markets.map((m) => m.cur)])];
const curList = CURS.slice(0, -1).join(", ") + " or " + CURS[CURS.length - 1];
const MEDIA = process.env.WEBSITE_MEDIA_DIR || join(ROOT, "media");
const OUT = process.env.OUT_DIR ? resolve(process.env.OUT_DIR) : join(ROOT, "dist"); // deploy builds into a temp folder, then swaps
const PREVIEW = !!process.env.PREVIEW;
// links into the app (/app/...). A preview build points at the app preview copied to app/ (hash routes).
const appHref = (u) => (PREVIEW && u.startsWith("/app/") ? (process.env.APP_ORIGIN ? process.env.APP_ORIGIN + u : `{{R}}app/index.html#${u.slice(4)}`) : u);
const cssOf = (f) => readFileSync(join(ROOT, "src", f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\n\s*/g, "").replace(/\s*([{};,>])\s*/g, "$1").replace(/;}/g, "}");
const CSS = cssOf("styles.css"), SCREEN_CSS = cssOf("screens.css");
let JS = readFileSync(join(ROOT, "src/site.js"), "utf8");
try { const { execFileSync } = await import("node:child_process"); JS = execFileSync("esbuild", ["--minify", "--target=es2017", "--loader=js"], { input: JS, encoding: "utf8", stdio: ["pipe", "pipe", "ignore"] }); } catch (e) { /* esbuild not installed: ship it unminified */ }
const hash = (s) => createHash("sha1").update(s).digest("hex").slice(0, 8);
const SITE_JS = `assets/site.${hash(JS)}.js`;

const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const inline = (t) => esc(t)
  .replace(/\[([^\]]+)\]\(((?:https?:\/\/|mailto:|\/)[^\s)]+)\)/g, (m, x, u) => `<a class="link" href="${u}"${/^https?:/.test(u) ? ' target="_blank" rel="noopener"' : ""}>${x}</a>`)
  .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
// Markdown for articles, job posts and legal pages: ## headings, - and 1. lists, **bold**, [links](…). Headings and lists
// don't need a blank line around them; a blank line starts a new paragraph, a single line break stays a <br>.
const mdHtml = (src, vars = {}) => {
  const out = [];
  let para = [], list = null;
  const flushP = () => { if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; };
  const flushL = () => { if (list) out.push(`<${list.t}>${list.items.map((x) => `<li>${inline(x)}</li>`).join("")}</${list.t}>`); list = null; };
  const text = String(Array.isArray(src) ? src.join("\n\n") : src || "").replace(/\r/g, "").replace(/\{\{(\w+)\}\}/g, (m, k) => (k in vars ? vars[k] : m));
  for (const raw of text.split("\n")) {
    const l = raw.trim();
    if (!l) { flushP(); flushL(); continue; }
    const h = l.match(/^(#{2,4})\s+(.+)$/);
    if (h) { flushP(); flushL(); out.push(`<h${h[1].length}${h[1].length === 2 ? ` id="${slugify(h[2])}"` : ""}>${inline(h[2])}</h${h[1].length}>`); continue; }
    const ol = l.match(/^\d+[.)]\s+(.+)$/), ul = l.match(/^[-*•]\s+(.+)$/);
    if (ol || ul) {
      const t = ol ? "ol" : "ul";
      flushP();
      if (list && list.t !== t) flushL();
      list = list || { t, items: [] };
      list.items.push((ol || ul)[1]);
      continue;
    }
    flushL();
    para.push(l);
  }
  flushP(); flushL();
  return out.join("\n");
};
// a long text with its headings beside it (articles, privacy, terms)
const reading = (html) => { const list = [...html.matchAll(/<h2 id="([^"]+)">([\s\S]*?)<\/h2>/g)]; return `<div class="wrap two"><div class="stick">${list.length > 1 ? `<nav class="toc" aria-label="Contents"><p>Contents</p><ul>${list.map(([, id, t]) => `<li><a href="#${id}">${t}</a></li>`).join("")}</ul></nav>` : ""}</div><div class="prose">${html}</div></div>`; };
const abs = (p) => C.domain.replace(/\/$/, "") + p;
const tel = (C.phone || "").replace(/[^\d+]/g, "");
const wa = (t) => `https://wa.me/${C.whatsapp}?text=${encodeURIComponent(t || "Hello dotindot, I'd like to talk about our business.")}`;
const today = new Date().toISOString().slice(0, 10);
const year = new Date().getFullYear();
const initials = (n) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const listOf = (a, word = "and") => (a.length < 2 ? a.join("") : `${a.slice(0, -1).join(", ")} ${word} ${a[a.length - 1]}`);
const fmtDate = (d, long) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: long ? "long" : "short", year: "numeric" });
const file = (p) => `/${String(p).replace(/^\//, "")}`;
// a quote says what kind of company it comes from, never who: names stay in the app
const testimonials = (C.testimonials || []).filter((t) => t && t.quote);
const team = (C.team || []).filter((p) => p && p.name);
const PROOF_LABELS = { clientsServed: "Clients served", countries: "Countries", adSpendManaged: "Ad spend managed", leadsGenerated: "Leads generated" };
const proof = (Array.isArray(C.proof) ? C.proof : Object.entries(C.proof || {}).filter(([k, v]) => !k.startsWith("_") && v).map(([k, v]) => ({ value: v, label: PROOF_LABELS[k] || k })))
  .filter((p) => p && p.value && p.label);
const svcBy = Object.fromEntries(services.map((x) => [x.slug, x])), stageBy = Object.fromEntries(stages.map((x) => [x.key, x]));
const NUM = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen"];
const Up = (t) => t[0].toUpperCase() + t.slice(1);
const WHAT = "AI-first marketing and technology company", COUNT = NUM[services.length] || String(services.length);
// where we are: the offices from the editor, otherwise the country
const based = locations.length ? listOf([...new Set(locations.map((l) => (l.city || "").replace(/[\s,-]*\d[\d\s-]{3,}$/, "") || l.name))]) + (locations.some((l) => !l.country || /india/i.test(l.country)) ? ", India" : "") : C.hq || "India";
const faqs = FAQS0.map(([q, a]) => [q, a.replace(/^In India\./, `In ${based}.`)]);
const faqOf = (...res) => faqs.filter(([q]) => res.some((r) => r.test(q)));

// solutions: from the website editor once it has them, otherwise src/solutions.json. The example screen of a built-in one stays with it (found by
// web address) until somebody uploads another picture. No field for a client: what a solution was built for is described, never named.
const slugify = (v) => String(v || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80).replace(/-+$/, "");
const lines = (v) => (Array.isArray(v) ? v : String(v || "").split("\n")).map((s) => String(s).replace(/^\s*[-•*]\s*/, "").trim()).filter(Boolean);
const BUILT_IN = Object.fromEntries(SOLUTIONS0.map((x) => [x.slug, x]));
const solutions = (Array.isArray(X.solutions) ? X.solutions : SOLUTIONS0).filter((x) => x && x.title).map((x) => {
  const b = BUILT_IN[x.slug] || {}, svc = (Array.isArray(x.services) ? x.services : String(x.services || "").split(/[,\n]/)).map((v) => v.trim()).filter((v) => svcBy[v]);
  // "Counter sales: Quotations and bills" is a heading with its text; a line without a colon stays one point
  const parts = lines(x.scope).map((l) => l.match(/^([^:]{2,60}):\s+(.+)$/) || [l, "", l]).map(([, h, t]) => [h, t]);
  const sol = { slug: x.slug || slugify(x.title), title: x.title, name: x.title === b.title ? b.name : x.title, industry: x.industry || "", lead: x.lead || "", summary: x.summary || "", tech: x.tech || "", connects: x.connects || "",
    parts, services: svc, group: b.group || (svc[0] ? svcBy[svc[0]].group : "software"), image: x.image ? file(x.image) : "", screen: !x.image && screens[b.slug] ? b.slug : "" };
  return { ...sol, page: !!(parts.length || sol.lead || sol.summary || sol.image) };
}).filter((x, i, all) => all.findIndex((y) => y.slug === x.slug) === i);
const solUrl = (x) => `/solutions/${x.slug}/`;
const solBy = Object.fromEntries(solutions.map((x) => [x.slug, x]));
const shown = (slug) => !!(solBy[slug] && solBy[slug].page);
const solGroups = ["automation", "software", "commerce", "marketing"].map((k) => ({ ...stageBy[k], list: solutions.filter((x) => x.group === k) })).filter((g) => g.list.length);
const solFor = (slug) => solutions.filter((x) => x.services.includes(slug));
const track = built.map(([n, w]) => `${n} ${w.replace("business ", "")}${n > 1 ? "s" : ""}`).join(", ");
const trackSaid = listOf(built.map(([n, w]) => `${NUM[n] || n} ${w}${n > 1 ? "s" : ""}`));
const why = reasons.map((r) => ({ ...r, proof: r.proof.replace("{services}", Up(COUNT)).replace("{built}", Up(trackSaid)) }));

// ---------- icons ----------
const svg = (d, cls = "") => `<svg${cls ? ` class="${cls}"` : ""} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const I = { chev: svg('<path d="m6 9 6 6 6-6"/>', "chev"), next: svg('<path d="m9 6 6 6-6 6"/>'), menu: svg('<path d="M4 7h16M4 12h16M4 17h16"/>'), close: svg('<path d="M6 6l12 12M18 6L6 18"/>') };
const dotMark = '<svg class="dface" viewBox="0 0 140 179" aria-hidden="true"><path class="d-body" d="M0 0H50.5A89.5 89.5 0 0 1 50.5 179H0Z"/><circle class="d-white" cx="52.5" cy="89.5" r="36"/><circle class="d-pupil" cx="52.5" cy="89.5" r="15.5"/></svg>';
const NODE = '<span class="node" aria-hidden="true"></span>';

// ---------- schema ----------
const postal = (l) => (l ? { "@type": "PostalAddress", streetAddress: l.address.replace(/\s*\n\s*/g, ", "), ...(l.city ? { addressLocality: l.city } : {}), addressCountry: l.country || "IN" } : { "@type": "PostalAddress", addressCountry: "IN" });
const ORG = {
  "@context": "https://schema.org", "@type": "Organization", "@id": abs("/#org"), name: C.name, alternateName: C.shortName, url: abs("/"), logo: abs("/assets/icon-512.png"), image: abs("/assets/og.png"), foundingDate: "2020",
  description: `${WHAT}: AI chatbots and assistants, AI automation, performance marketing, social media management, SEO and AI search, influencer marketing, branding and design, video production, e-commerce management, website design and development, ERP and custom software.`,
  email: C.email, telephone: C.phone, areaServed: "Worldwide", address: postal(locations.find((l) => l.hq) || locations[0]),
  ...(locations.length ? { location: locations.map((l) => ({ "@type": "Place", name: `${C.name}, ${l.name}`, address: postal(l), ...(l.phone ? { telephone: l.phone } : {}) })) } : {}),
  sameAs: SOCIALS.filter((s) => !["whatsapp", "telegram"].includes(s.platform)).map((s) => s.url), knowsAbout: services.map((s) => s.aka.replace(/^./, (c) => c.toUpperCase())).concat(["Artificial intelligence in marketing and business", "Generative engine optimisation", "Conversion rate optimisation"]),
  slogan: "From the first click to the final invoice.",
  ...(team.some((p) => /founder/i.test(p.role)) ? { founder: team.filter((p) => /founder/i.test(p.role)).map((p) => ({ "@type": "Person", name: p.name, jobTitle: p.role })) } : {}),
  contactPoint: { "@type": "ContactPoint", contactType: "sales", email: C.email, telephone: C.phone, areaServed: "Worldwide", availableLanguage: ["English"] },
};
const SITE = { "@context": "https://schema.org", "@type": "WebSite", "@id": abs("/#site"), url: abs("/"), name: C.name, publisher: { "@id": abs("/#org") }, inLanguage: "en" };
const crumbsLd = (items) => ({ "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: items.map(([name, url], i) => ({ "@type": "ListItem", position: i + 1, name, item: abs(url) })) });
const faqLd = (qa) => ({ "@context": "https://schema.org", "@type": "FAQPage", mainEntity: qa.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) });

// ---------- layout ----------
const COMPANY = [["/about/", "About us"], ["/insights/", "Insights"], ["/careers/", "Careers"]];
const NAV = [["what", "What we do"], ["sols", "Solutions"], ["/ai-first/", "AI-first"], ["/why-dotindot/", "Why dotindot"], ["/process/", "How we work"], ["company", "Company"], ["/contact/", "Contact"]];
const cur = (path, p) => (path.startsWith(p) ? ' aria-current="page"' : "");
function header(path) {
  const inCompany = COMPANY.some(([p]) => path.startsWith(p)), svcPath = path.startsWith("/services/"), solPath = path.startsWith("/solutions/");
  const items = NAV.map(([p, l]) => {
    if (p === "what") return `<li class="has-sub big"><button class="nav-link" type="button" aria-expanded="false" aria-controls="m-what"${svcPath ? ' aria-current="true"' : ""}>${l} ${I.chev}</button>
<div class="sub mega" id="m-what"><div class="wrap"><ol class="line">${stages.map((s) => `<li class="stn">${NODE}<div class="stn-h"><b>${esc(s.name)}</b><span>${esc(s.moment)}</span></div>${services.filter((x) => x.group === s.key).map((x) => `<a href="/services/${x.slug}/"${cur(path, `/services/${x.slug}/`)}>${esc(x.name)}</a>`).join("")}</li>`).join("")}</ol>
<p class="mega-foot"><a class="link" href="/services/">All services on one page</a><a class="link" href="/services/#pick">Find the right service</a></p></div></div></li>`;
    if (p === "sols") return !solutions.length ? "" : `<li class="has-sub big"><button class="nav-link" type="button" aria-expanded="false" aria-controls="m-sols"${solPath ? ' aria-current="true"' : ""}>${l} ${I.chev}</button>
<div class="sub mega" id="m-sols"><div class="wrap"><div class="mega-cols">${solGroups.map((g) => `<div><b>${esc(g.name)}</b>${g.list.map((x) => `<a href="${x.page ? solUrl(x) : "/solutions/"}"${cur(path, solUrl(x))}>${esc(x.name)}</a>`).join("")}</div>`).join("")}</div>
<p class="mega-foot"><a class="link" href="/solutions/">All solutions on one page</a><a class="link" href="/solutions/#technology">What they are built with</a></p></div></div></li>`;
    if (p === "company") return `<li class="has-sub"><button class="nav-link" type="button" aria-expanded="false" aria-controls="m-company"${inCompany ? ' aria-current="true"' : ""}>${l} ${I.chev}</button><div class="sub" id="m-company">${COMPANY.map(([u, t]) => `<a href="${u}"${cur(path, u)}>${t}</a>`).join("")}</div></li>`;
    return `<li><a class="nav-link" href="${p}"${cur(path, p)}>${l}</a></li>`;
  }).join("");
  return `<div class="top"><div class="wrap"><p>${WHAT}, working since 2020</p><nav aria-label="Contact"><a href="tel:${tel}">${esc(C.phoneDisplay)}</a><a href="${wa()}" target="_blank" rel="noopener">WhatsApp</a><a href="mailto:${C.email}">${C.email}</a></nav></div></div>
<header class="hdr"><div class="wrap hdr-in">
<a class="logo" href="/" aria-label="${esc(C.name)}, home"><img src="/assets/wordmark-color.svg" alt="dotindot." width="146" height="28"></a>
<nav class="nav" aria-label="Main"><ul>${items}</ul></nav>
<div class="hdr-act"><a class="btn sm" href="/free-audit/"><span class="full">Request a free audit</span><span class="brief">Free audit</span></a></div>
<a class="btn sm cta-s" href="/free-audit/">Free audit</a>
<button class="burger" type="button" aria-label="Open menu" aria-expanded="false" aria-controls="mnav">${I.menu}</button>
</div></header>
<div class="mnav" id="mnav" role="dialog" aria-modal="true" aria-label="Menu">
<div class="mnav-top"><a class="logo" href="/" aria-label="${esc(C.name)}, home"><img src="/assets/wordmark-color.svg" alt="dotindot." width="138" height="26"></a><button class="mnav-close" type="button" aria-label="Close menu">${I.close}</button></div>
<nav aria-label="Menu"><details${svcPath ? " open" : ""}><summary>What we do ${I.chev}</summary><div><a href="/services/"><b>All services</b></a>${stages.map((s) => `<p class="mnav-h">${esc(s.name)}</p>${services.filter((x) => x.group === s.key).map((x) => `<a href="/services/${x.slug}/">${esc(x.name)}</a>`).join("")}`).join("")}</div></details>
${solutions.length ? `<details${solPath ? " open" : ""}><summary>Solutions ${I.chev}</summary><div><a href="/solutions/"><b>All solutions</b></a>${solGroups.map((g) => `<p class="mnav-h">${esc(g.name)}</p>${g.list.map((x) => `<a href="${x.page ? solUrl(x) : "/solutions/"}">${esc(x.name)}</a>`).join("")}`).join("")}</div></details>` : ""}
${[...NAV.filter(([p]) => p.startsWith("/") && p !== "/contact/"), ...COMPANY, ["/contact/", "Contact"]].map(([p, l]) => `<a href="${p}"${cur(path, p)}>${l}</a>`).join("")}</nav>
<div class="mnav-foot"><a class="btn" href="/free-audit/">Request a free audit</a><p><a href="tel:${tel}">Call</a><a href="${wa()}" target="_blank" rel="noopener">WhatsApp</a><a href="mailto:${C.email}">Email</a></p></div>
</div>`;
}

function footer() {
  const soc = SOCIALS.map((s) => `<li><a href="${esc(s.url)}" rel="me" aria-label="${esc(C.name)} on ${esc(s.name)}" title="${esc(s.name)}">${SOCIAL_ICON[s.platform] || SOCIAL_ICON.other}</a></li>`).join("");
  return newTab(`<footer class="ftr"><div class="wrap">
<div class="ftr-grid${solutions.length ? " six" : ""}">
<div class="ftr-brand"><img src="/assets/wordmark-color.svg" alt="dotindot." width="150" height="29"><p>${esc(C.name)} is an ${WHAT}. We bring customers to your business and build the systems that serve them.</p>
<div class="c"><a href="tel:${tel}">${esc(C.phoneDisplay)}</a><a href="mailto:${C.email}">${C.email}</a><a href="${wa()}">WhatsApp</a></div>
${locations.length ? `<p><a href="/contact/#offices">Offices</a>: ${locations.map((l) => esc(l.name)).join(", ")}</p>` : ""}
${soc ? `<ul class="social" aria-label="Follow us">${soc}</ul>` : ""}</div>
<div><h2>What we do</h2><ul>${services.map((s) => `<li><a href="/services/${s.slug}/">${esc(s.name)}</a></li>`).join("")}</ul></div>
${solutions.length ? `<div><h2>Solutions</h2><ul>${solutions.map((x) => `<li><a href="${x.page ? solUrl(x) : "/solutions/"}">${esc(x.name)}</a></li>`).join("")}</ul></div>` : ""}
<div><h2>Company</h2><ul><li><a href="/ai-first/">What AI-first means</a></li><li><a href="/why-dotindot/">Why dotindot</a></li><li><a href="/process/">How we work</a></li><li><a href="/about/">About us</a></li><li><a href="/insights/">Insights</a></li><li><a href="/careers/">Careers</a></li><li><a href="/contact/">Contact</a></li></ul></div>
<div><h2>Free tools</h2><ul><li><a href="/free-audit/">Free audit</a></li><li><a href="/speed-test/">Website speed test</a></li><li><a href="/growth-score/">Marketing health check</a></li></ul></div>
<div><h2>Markets</h2><ul>${markets.map((m) => `<li><a href="/markets/${m.slug}/">${esc(m.country)}</a></li>`).join("")}</ul></div>
</div>
<div class="ftr-bot"><span>© ${year} ${esc(C.name)}</span>
<nav aria-label="Legal"><a href="/privacy/">Privacy</a><a href="/terms/">Terms</a><a href="/picture-credits/">Picture credits</a><a href="/llms.txt">llms.txt</a></nav>
<span class="logins"><a href="${appHref(C.clientLogin)}" rel="nofollow">Client login</a><a href="${appHref(C.employeeLogin)}" rel="nofollow">Employee login</a></span></div>
</div></footer>`);
}
// every link in the footer opens in a new tab (except email and phone links; a preview host can't open its own pages in one)
const newTab = (html) => html.replace(/<a (?![^>]*target=)([^>]*href="(?!mailto:|tel:)[^"]*"[^>]*)>/g, (m, attrs) => PREVIEW && !/href="https?:/.test(attrs) ? m :
  `<a ${/\brel="/.test(attrs) ? attrs.replace(/\brel="([^"]*)"/, (x, r) => `rel="${r} noopener"`) : attrs + ' rel="noopener"'} target="_blank">`);
const SOCIAL_ICON = {
  instagram: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5.5"/><circle cx="12" cy="12" r="4.2"/><circle cx="17.6" cy="6.4" r="1" fill="currentColor" stroke="none"/></svg>',
  facebook: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M13.5 22v-8.2h2.8l.4-3.2h-3.2V8.6c0-.9.3-1.6 1.6-1.6h1.7V4.1c-.3 0-1.3-.1-2.5-.1-2.5 0-4.2 1.5-4.2 4.3v2.3H7.3v3.2h2.8V22z"/></svg>',
  youtube: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M22.6 7.2a2.8 2.8 0 0 0-2-2C18.9 4.8 12 4.8 12 4.8s-6.9 0-8.6.4a2.8 2.8 0 0 0-2 2C1 8.9 1 12 1 12s0 3.1.4 4.8a2.8 2.8 0 0 0 2 2c1.7.4 8.6.4 8.6.4s6.9 0 8.6-.4a2.8 2.8 0 0 0 2-2c.4-1.7.4-4.8.4-4.8s0-3.1-.4-4.8zM9.8 15.1V8.9l5.7 3.1z"/></svg>',
  linkedin: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4.98 3.5a2.5 2.5 0 1 1 0 5 2.5 2.5 0 0 1 0-5zM3 9.5h4V21H3zM9.5 9.5h3.8v1.6h.1c.5-1 1.8-2 3.8-2 4 0 4.8 2.6 4.8 6V21h-4v-5.2c0-1.2 0-2.9-1.8-2.9s-2 1.4-2 2.8V21h-4z"/></svg>',
  x: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M17.8 3h3.1l-6.8 7.7L22 21h-6.2l-4.9-6.4L5.3 21H2.2l7.3-8.3L2 3h6.4l4.4 5.8zm-1.1 16.2h1.7L7.4 4.7H5.6z"/></svg>',
  threads: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.186 24h-.007c-3.581-.024-6.334-1.205-8.184-3.509C2.35 18.44 1.5 15.586 1.472 12.01v-.017c.03-3.579.879-6.43 2.525-8.482C5.845 1.205 8.6.024 12.18 0h.014c2.746.02 5.043.725 6.826 2.098 1.677 1.29 2.858 3.13 3.509 5.467l-2.04.569c-1.104-3.96-3.898-5.984-8.304-6.015-2.91.022-5.11.936-6.54 2.717C4.307 6.504 3.616 8.914 3.589 12c.027 3.086.718 5.496 2.057 7.164 1.43 1.783 3.631 2.698 6.54 2.717 2.623-.02 4.358-.631 5.8-2.045 1.647-1.613 1.618-3.593 1.09-4.798-.31-.71-.873-1.3-1.634-1.75-.192 1.352-.622 2.446-1.284 3.272-.886 1.102-2.14 1.704-3.73 1.79-1.202.065-2.361-.218-3.259-.801-1.063-.689-1.685-1.74-1.752-2.964-.065-1.19.408-2.285 1.33-3.082.88-.76 2.119-1.207 3.583-1.291a13.853 13.853 0 0 1 3.02.142c-.126-.742-.375-1.332-.75-1.757-.513-.586-1.308-.883-2.359-.89h-.029c-.844 0-1.992.232-2.721 1.32L7.734 7.847c.98-1.454 2.568-2.256 4.478-2.256h.044c3.194.02 5.097 1.975 5.287 5.388.108.046.216.094.321.142 1.49.7 2.58 1.761 3.154 3.07.797 1.82.871 4.79-1.548 7.158-1.85 1.81-4.094 2.628-7.277 2.65Zm1.003-11.69c-.242 0-.487.007-.739.021-1.836.103-2.98.946-2.916 2.143.067 1.256 1.452 1.839 2.784 1.767 1.224-.065 2.818-.543 3.086-3.71a10.5 10.5 0 0 0-2.215-.221z"/></svg>',
  whatsapp: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413Z"/></svg>',
  tiktok: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z"/></svg>',
  pinterest: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.017 0C5.396 0 .029 5.367.029 11.987c0 5.079 3.158 9.417 7.618 11.162-.105-.949-.199-2.403.041-3.439.219-.937 1.406-5.957 1.406-5.957s-.359-.72-.359-1.781c0-1.663.967-2.911 2.168-2.911 1.024 0 1.518.769 1.518 1.688 0 1.029-.653 2.567-.992 3.992-.285 1.193.6 2.165 1.775 2.165 2.128 0 3.768-2.245 3.768-5.487 0-2.861-2.063-4.869-5.008-4.869-3.41 0-5.409 2.562-5.409 5.199 0 1.033.394 2.143.889 2.741.099.12.112.225.085.345-.09.375-.293 1.199-.334 1.363-.053.225-.172.271-.401.165-1.495-.69-2.433-2.878-2.433-4.646 0-3.776 2.748-7.252 7.92-7.252 4.158 0 7.392 2.967 7.392 6.923 0 4.135-2.607 7.462-6.233 7.462-1.214 0-2.354-.629-2.758-1.379l-.749 2.848c-.269 1.045-1.004 2.352-1.498 3.146 1.123.345 2.306.535 3.55.535 6.607 0 11.985-5.365 11.985-11.987C23.97 5.39 18.592.026 11.985.026L12.017 0z"/></svg>',
  behance: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M16.969 16.927a2.561 2.561 0 0 0 1.901.677 2.501 2.501 0 0 0 1.531-.475c.362-.235.636-.584.779-.99h2.585a5.091 5.091 0 0 1-1.9 2.896 5.292 5.292 0 0 1-3.091.88 5.839 5.839 0 0 1-2.284-.433 4.871 4.871 0 0 1-1.723-1.211 5.657 5.657 0 0 1-1.08-1.874 7.057 7.057 0 0 1-.383-2.393c-.005-.8.129-1.595.396-2.349a5.313 5.313 0 0 1 5.088-3.604 4.87 4.87 0 0 1 2.376.563c.661.362 1.231.87 1.668 1.485a6.2 6.2 0 0 1 .943 2.133c.194.821.263 1.666.205 2.508h-7.699c-.063.79.184 1.574.688 2.187ZM6.947 4.084a8.065 8.065 0 0 1 1.928.198 4.29 4.29 0 0 1 1.49.638c.418.303.748.711.958 1.182.241.579.357 1.203.341 1.83a3.506 3.506 0 0 1-.506 1.961 3.726 3.726 0 0 1-1.503 1.287 3.588 3.588 0 0 1 2.027 1.437c.464.747.697 1.615.67 2.494a4.593 4.593 0 0 1-.423 2.032 3.945 3.945 0 0 1-1.163 1.413 5.114 5.114 0 0 1-1.683.807 7.135 7.135 0 0 1-1.928.259H0V4.084h6.947Zm-.235 12.9c.308.004.616-.029.916-.099a2.18 2.18 0 0 0 .766-.332c.228-.158.411-.371.534-.619.142-.317.208-.663.191-1.009a2.08 2.08 0 0 0-.642-1.715 2.618 2.618 0 0 0-1.696-.505h-3.54v4.279h3.471Zm13.635-5.967a2.13 2.13 0 0 0-1.654-.619 2.336 2.336 0 0 0-1.163.259 2.474 2.474 0 0 0-.738.62 2.359 2.359 0 0 0-.396.792c-.074.239-.12.485-.137.734h4.769a3.239 3.239 0 0 0-.679-1.785l-.002-.001Zm-13.813-.648a2.254 2.254 0 0 0 1.423-.433c.399-.355.607-.88.56-1.413a1.916 1.916 0 0 0-.178-.891 1.298 1.298 0 0 0-.495-.533 1.851 1.851 0 0 0-.711-.274 3.966 3.966 0 0 0-.835-.073H3.241v3.631h3.293v-.014ZM21.62 5.122h-5.976v1.527h5.976V5.122Z"/></svg>',
  dribbble: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 24C5.385 24 0 18.615 0 12S5.385 0 12 0s12 5.385 12 12-5.385 12-12 12zm10.12-10.358c-.35-.11-3.17-.953-6.384-.438 1.34 3.684 1.887 6.684 1.992 7.308 2.3-1.555 3.936-4.02 4.395-6.87zm-6.115 7.808c-.153-.9-.75-4.032-2.19-7.77l-.066.02c-5.79 2.015-7.86 6.025-8.04 6.4 1.73 1.358 3.92 2.166 6.29 2.166 1.42 0 2.77-.29 4-.814zm-11.62-2.58c.232-.4 3.045-5.055 8.332-6.765.135-.045.27-.084.405-.12-.26-.585-.54-1.167-.832-1.74C7.17 11.775 2.206 11.71 1.756 11.7l-.004.312c0 2.633.998 5.037 2.634 6.855zm-2.42-8.955c.46.008 4.683.026 9.477-1.248-1.698-3.018-3.53-5.558-3.8-5.928-2.868 1.35-5.01 3.99-5.676 7.17zM9.6 2.052c.282.38 2.145 2.914 3.822 6 3.645-1.365 5.19-3.44 5.373-3.702-1.81-1.61-4.19-2.586-6.795-2.586-.825 0-1.63.1-2.4.285zm10.335 3.483c-.218.29-1.935 2.493-5.724 4.04.24.49.47.985.68 1.486.08.18.15.36.22.53 3.41-.43 6.8.26 7.14.33-.02-2.42-.88-4.64-2.31-6.38z"/></svg>',
  github: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12"/></svg>',
  medium: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M4.21 0A4.201 4.201 0 0 0 0 4.21v15.58A4.201 4.201 0 0 0 4.21 24h15.58A4.201 4.201 0 0 0 24 19.79v-1.093c-.137.013-.278.02-.422.02-2.577 0-4.027-2.146-4.09-4.832a7.592 7.592 0 0 1 .022-.708c.093-1.186.475-2.241 1.105-3.022a3.885 3.885 0 0 1 1.395-1.1c.468-.237 1.127-.367 1.664-.367h.023c.101 0 .202.004.303.01V4.211A4.201 4.201 0 0 0 19.79 0Zm.198 5.583h4.165l3.588 8.435 3.59-8.435h3.864v.146l-.019.004c-.705.16-1.063.397-1.063 1.254h-.003l.003 10.274c.06.676.424.885 1.063 1.03l.02.004v.145h-4.923v-.145l.019-.005c.639-.144.994-.353 1.054-1.03V7.267l-4.745 11.15h-.261L6.15 7.569v9.445c0 .857.358 1.094 1.063 1.253l.02.004v.147H4.405v-.147l.019-.004c.705-.16 1.065-.397 1.065-1.253V6.987c0-.857-.358-1.094-1.064-1.254l-.018-.004zm19.25 3.668c-1.086.023-1.733 1.323-1.813 3.124H24V9.298a1.378 1.378 0 0 0-.342-.047Zm-1.862 3.632c-.1 1.756.86 3.239 2.204 3.634v-3.634z"/></svg>',
  telegram: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg>',
  google: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19.527 4.799c1.212 2.608.937 5.678-.405 8.173-1.101 2.047-2.744 3.74-4.098 5.614-.619.858-1.244 1.75-1.669 2.727-.141.325-.263.658-.383.992-.121.333-.224.673-.34 1.008-.109.314-.236.684-.627.687h-.007c-.466-.001-.579-.53-.695-.887-.284-.874-.581-1.713-1.019-2.525-.51-.944-1.145-1.817-1.79-2.671L19.527 4.799zM8.545 7.705l-3.959 4.707c.724 1.54 1.821 2.863 2.871 4.18.247.31.494.622.737.936l4.984-5.925-.029.01c-1.741.601-3.691-.291-4.392-1.987a3.377 3.377 0 0 1-.209-.716c-.063-.437-.077-.761-.004-1.198l.001-.007zM5.492 3.149l-.003.004c-1.947 2.466-2.281 5.88-1.117 8.77l4.785-5.689-.058-.05-3.607-3.035zM14.661.436l-3.838 4.563a.295.295 0 0 1 .027-.01c1.6-.551 3.403.15 4.22 1.626.176.319.323.683.377 1.045.068.446.085.773.012 1.22l-.003.016 3.836-4.561A8.382 8.382 0 0 0 14.67.439l-.009-.003zM9.466 5.868L14.162.285l-.047-.012A8.31 8.31 0 0 0 11.986 0a8.439 8.439 0 0 0-6.169 2.766l-.016.018 3.665 3.084z"/></svg>',
  other: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>',
};

const INDEX = [];
const href = (p) => "{{R}}" + p.replace(/^\//, "") + (PREVIEW && p.endsWith("/") ? "index.html" : "");
const CHAT_LINKS = Object.fromEntries([["/free-audit/", "Request a free audit"], ["/contact/", "Contact us"], ["/services/", "All services"], ["/ai-first/", "What AI-first means"], ["/solutions/", "See the solutions"], ["/why-dotindot/", "Why dotindot"], ["/process/", "How we work"],
  ["/speed-test/", "Test your website's speed"], ["/growth-score/", "Take the marketing health check"], ["/insights/", "Read our insights"], ["/markets/", "Markets we serve"], ["/about/", "About dotindot"],
  ...services.map((x) => [`/services/${x.slug}/`, x.name]), ...solutions.filter((x) => x.page).map((x) => [solUrl(x), x.title]), ...markets.map((m) => [`/markets/${m.slug}/`, `Working with companies in ${m.name}`]),
  ...insights.map((a) => [`/insights/${a.slug}/`, a.title])].map(([p, t]) => [p, [t, href(p)]]));
// what search engines show: a title of about 65 characters (our name goes first when there's no room), a description of about 160
const fitTitle = (t) => (t.length > 66 && t.endsWith(` | ${C.name}`) ? t.slice(0, -(C.name.length + 3)) : t);
const fitDesc = (d) => {
  if (d.length <= 170) return d;
  const whole = d.slice(0, 161).match(/^[\s\S]*[.!?](?= )/);
  return whole && whole[0].length > 70 ? whole[0] : `${d.slice(0, 157).replace(/[\s,;:]+\S*$/, "")}…`;
};
function layout({ path, title, desc, body, ld = [], noindex = false, type = "website", fullTitle, og = "", ogImage = "", crumbs: trail = null, kind = "" }) {
  const url = abs(path);
  const t0 = fitTitle(fullTitle || `${title} | ${C.name}`), ov = (SEO.pages || {})[path] || {};
  if (!noindex) INDEX.push({ path, title: t0, description: fitDesc(desc), kind: kind || (type === "article" ? "article" : "page") });
  const t = ov.title || t0;
  desc = ov.description || fitDesc(desc);
  const ogImg = ogImage ? file(ogImage) : og && existsSync(join(ROOT, `assets/og/${og}.jpg`)) ? `/assets/og/${og}.jpg` : "/assets/og.png";
  const page = { "@context": "https://schema.org", "@type": path.startsWith("/contact") ? "ContactPage" : path.startsWith("/about") ? "AboutPage" : "WebPage", "@id": url + "#webpage", url, name: t, description: desc, inLanguage: "en", isPartOf: { "@id": abs("/#site") }, about: { "@id": abs("/#org") }, primaryImageOfPage: abs(ogImg), speakable: { "@type": "SpeakableSpecification", cssSelector: ["h1", ".lead"] }, ...(trail ? { breadcrumb: crumbsLd(trail) } : {}) };
  const verify = [C.verify && C.verify.google ? `<meta name="google-site-verification" content="${esc(C.verify.google)}">` : "", C.verify && C.verify.bing ? `<meta name="msvalidate.01" content="${esc(C.verify.bing)}">` : ""].join("");
  const ga = C.ga4 ? `<script async src="https://www.googletagmanager.com/gtag/js?id=${C.ga4}"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config','${C.ga4}',{anonymize_ip:true})</script>` : "";
  const cfg = { intake: C.leadIntakeUrl, whatsapp: C.whatsapp, email: C.email, preview: PREVIEW, psiKey: C.pageSpeedApiKey || "",
    chat: CHAT.enabled ? { api: "/api/chat", name: CHAT.name || "Dot", greeting: CHAT.greeting || "", privacy: href("/privacy/"), links: CHAT_LINKS } : null };
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1${PREVIEW ? "" : ",viewport-fit=cover"}">
<title>${esc(t)}</title>
<meta name="description" content="${esc(desc)}">
<link rel="canonical" href="${url}">
<meta name="robots" content="${noindex ? "noindex,follow" : "index,follow,max-image-preview:large,max-snippet:-1"}">
<meta name="color-scheme" content="light only"><meta name="theme-color" content="#ffffff">
<link rel="icon" href="/favicon.ico?v=3" sizes="48x48"><link rel="icon" href="/assets/favicon.svg?v=3" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png?v=3"><link rel="manifest" href="/manifest.webmanifest">
<link rel="alternate" hreflang="en" href="${url}"><link rel="alternate" hreflang="x-default" href="${url}"><link rel="alternate" type="text/plain" title="LLM summary" href="/llms.txt">${verify}
<meta property="og:type" content="${type}"><meta property="og:site_name" content="${esc(C.name)}"><meta property="og:title" content="${esc(t)}"><meta property="og:description" content="${esc(desc)}"><meta property="og:url" content="${url}"><meta property="og:image" content="${abs(ogImg)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="${esc(C.name)}: ${esc(title || "From the first click to the final invoice.")}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="${esc(t)}"><meta name="twitter:description" content="${esc(desc)}"><meta name="twitter:image" content="${abs(ogImg)}"><meta property="og:locale" content="en_GB">
<link rel="preload" href="/assets/fonts/archivo.woff2" as="font" type="font/woff2" crossorigin>
<script>document.documentElement.classList.add("js");setTimeout(function(){if(!window.__ddReady)document.documentElement.classList.remove("js")},4000)</script>
<style>${CSS}${/class="ui[ "]/.test(body) ? SCREEN_CSS : ""}</style>
${[ORG, SITE, ...(noindex ? [] : [page]), ...ld].map((o) => `<script type="application/ld+json">${JSON.stringify(o)}</script>`).join("\n")}
${ga}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
${header(path)}
<main id="main" tabindex="-1">
${body}
</main>
${footer()}
<script>window.__DD=${JSON.stringify(cfg)}</script>
<script defer src="/${SITE_JS}"></script>
</body></html>`;
}

// ---------- shared blocks ----------
const H1 = (t, cls = "h-page") => `<h1 class="${cls}">${esc(t)}</h1>`;
const H2 = (t, cls = "h-sec", id = "") => `<h2 class="${cls}"${id ? ` id="${id}"` : ""}>${esc(t)}</h2>`;
// a section's title on the left, the words (and a link to more) on the right; one below the other on a phone
const head = (h, p = "", more = "", id = "") => `<div class="head">${H2(h, "h-sec", id)}${p || more ? `<div>${p ? `<p class="lead">${p}</p>` : ""}${more}</div>` : ""}</div>`;
const more = (to, label) => `<a class="link more" href="${to}">${esc(label)}</a>`;
const crumbs = (items) => `<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a>${items.map(([n, u]) => (u ? `<span><a href="${u}">${esc(n)}</a></span>` : `<span aria-current="page">${esc(n)}</span>`)).join("")}</nav>`;
const phead = ({ h, lead, trail = [], btns = "", cls = "", after = "", pic = "" }) => {
  const way = trail.length ? crumbs(trail) : "", text = lead ? `<p class="lead">${lead}</p>` : "", keys = btns ? `<div class="btns">${btns}</div>` : "";
  return pic ? `<section class="phead shead pic cut ${cls}"><div class="wrap">${way}<div class="side"><div>${H1(h)}${text}${keys}</div><div class="edge">${photo(pic, { sizes: "(max-width:699px) 62vw, (max-width:899px) 100vw, 54vw", first: true })}</div></div>${after}</div></section>`
    : `<section class="phead ${cls}"><div class="wrap">${way}<div class="ph-t">${H1(h)}${text || keys ? `<div>${text}${keys}</div>` : ""}</div>${after}</div></section>`;
};
const ticks = (list, cls = "") => `<ul class="ticks${cls ? " " + cls : ""}">${list.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
// what a solution looks like: the example screen that comes with it, or the picture somebody uploaded in the editor
const SAMPLE = "Example screen with sample data.";
const screen = (key) => `<figure class="scr" role="img" aria-label="Example screen: ${esc(screens[key][0])}"><div class="ui" data-nosnippet><div>${screens[key][1]}</div></div></figure>`;
const view = (x) => (x.image ? `<figure class="shot"><img src="${esc(x.image)}" alt="${esc(x.title)}" loading="lazy" decoding="async"></figure>` : x.screen ? screen(x.screen) : "");
// ---------- photographs ----------
// Scenes from daily work, uncovered from left to right by the orange line as they come into view (site.js, styles.css). src/photos.json names the
// photographer of each one; tools/photo.py prepares new ones. The team can put a picture of its own in the place of any of them (Website → Photos).
const PHOTOS = JSON.parse(readFileSync(join(ROOT, "src/photos.json"), "utf8")), OWN = X.photos && typeof X.photos === "object" ? X.photos : {}, SHOWN = new Set();
// the file name carries the picture's own mark, so that browsers can keep it for a year
const photoFiles = Object.fromEntries(readdirSync(join(ROOT, "assets/photos")).filter((f) => f.endsWith(".webp")).map((f) => [f, f.replace(/\.webp$/, `.${hash(readFileSync(join(ROOT, "assets/photos", f)))}.webp`)]));
const photoUrl = (key, cut, w) => `/assets/photos/${photoFiles[`${key}-${cut}-${w}.webp`]}`;
const ownPhoto = (key) => (OWN[key] && OWN[key].image && existsSync(join(MEDIA, OWN[key].image.replace(/^media\//, ""))) ? OWN[key] : null);
const photo = (key, { cut = "s", sizes = "100vw", first = false, alt, cls = "" } = {}) => {
  const p = PHOTOS[key], own = ownPhoto(key);
  if (!p) return "";
  const says = esc(alt ?? (own ? own.alt || "" : p.alt)), how = `alt="${says}"${first ? ' fetchpriority="high"' : ' loading="lazy"'} decoding="async"`;
  if (own) {
    const small = own.image.replace(/\.webp$/, "-800.webp"), both = existsSync(join(MEDIA, small.replace(/^media\//, "")));
    return `<span class="ph${cls && ` ${cls}`}"><img src="${esc(file(own.image))}"${both ? ` srcset="${esc(file(small))} 800w, ${esc(file(own.image))} 1800w" sizes="${sizes}"` : ""} ${how}></span>`;
  }
  SHOWN.add(key);
  const k = p[cut] ? cut : "s", list = p[k], [w, h] = list[list.length - 1];
  return `<span class="ph${cls && ` ${cls}`}" style="--tone:${p.tone}${p.at && k === "s" ? `;--at:${p.at}` : ""}"><img src="${photoUrl(key, k, list[Math.min(1, list.length - 1)][0])}" srcset="${list.map(([n]) => `${photoUrl(key, k, n)} ${n}w`).join(", ")}" sizes="${sizes}" width="${w}" height="${h}" ${how}></span>`;
};
// one across the whole page, the line along its lower edge
const band = (key, opt = {}) => `<div class="band">${photo(key, { cut: "w", cls: "drift", ...opt })}</div>`;
// the scene behind an example screen: where the work happens, and the software for it
const sceneOf = (x) => photoOf[x.slug] || (stageBy[x.group] || stages[0]).photo;
const stack = (x, opt = {}) => (x.image ? view(x) : `<div class="stack">${photo(sceneOf(x), { sizes: "(max-width:699px) 62vw, (max-width:899px) 100vw, 62vw", alt: "", ...opt })}${view(x)}</div>`);
// where a service or a solution sits on the line
const miniLine = (on, label = "Where this sits on the line") => `<nav class="mini" aria-label="${label}"><ol class="line">${stages.map((s) => `<li class="stn${on.includes(s.key) ? " on" : ""}">${NODE}<a href="/services/#${s.key}"><span class="full">${esc(s.name)}</span><span class="brief">${esc(s.brief)}</span></a></li>`).join("")}</ol></nav>`;
const interestOpts = (pre) => stages.map((g) => `<optgroup label="${esc(g.name)}">${services.filter((s) => s.group === g.key).map((s) => `<option${pre && pre === s.slug ? " selected" : ""}>${esc(s.name)}</option>`).join("")}</optgroup>`).join("") + "<option>Not sure yet</option>";
const budgetSel = `<select name="budget" data-budget><option value="">Prefer not to say</option><option>Under $1,500 a month</option><option>$1,500 – $5,000 a month</option><option>$5,000 – $15,000 a month</option><option>$15,000+ a month</option><option>A one-off project</option></select>`;
const leadForm = (id, { pre = "", next = "/thanks/", button = "Send enquiry", website = false } = {}) => `<form class="form" data-lead="${id}" data-next="${next}" action="mailto:${C.email}" method="post" enctype="text/plain" novalidate>
<label>Name<input name="name" autocomplete="name" required></label>
<label>Company<input name="company" autocomplete="organization"></label>
<label>Phone or WhatsApp<input name="phone" type="tel" inputmode="tel" autocomplete="tel"></label>
<label>Email<input name="email" type="email" inputmode="email" autocomplete="email"></label>
${website ? '<label class="full">Website or main social account<input name="website" inputmode="url" placeholder="https://"></label>' : ""}
<label>What do you need?<select name="interest">${pre ? "" : '<option value="">Please choose</option>'}${interestOpts(pre)}</select></label>
<label>Monthly budget${budgetSel}</label>
<label class="full"><span>What do you want to achieve? <small>(optional)</small></span><textarea name="message" rows="4"></textarea></label>
<label class="hp" aria-hidden="true">Leave this empty<input name="website_url_hp" tabindex="-1" autocomplete="off"></label>
<div class="full form-foot"><button class="btn" type="submit">${esc(button)}</button><span class="fine">A specialist replies within one working day.</span><p class="status" role="status" aria-live="polite"></p></div>
</form>`;
const talk = (id, { title = "Tell us about your business", text = "Write a few lines about what you want to change. A specialist replies within one working day, and the first review is free.", pre = "", cls = "rule" } = {}) => `<section class="sec ${cls}" id="talk"><div class="wrap two">
<div class="stick">${H2(title)}<p class="lead gap">${esc(text)}</p>
<div class="direct"><a href="tel:${tel}"><span>Call</span><b>${esc(C.phoneDisplay)}</b></a><a href="${wa()}" target="_blank" rel="noopener"><span>WhatsApp</span><b>${esc(C.phoneDisplay)}</b></a><a href="mailto:${C.email}"><span>Email</span><b>${C.email}</b></a></div></div>
<div>${leadForm(id, { pre })}</div>
</div></section>`;
const faqBlock = (qa) => `<div class="faq">${qa.map(([q, a]) => `<details><summary>${esc(q)}</summary><div class="ans"><p>${esc(a)}</p></div></details>`).join("")}</div>`;
const faqSec = (title, qa, cls = "", more = "") => (qa.length ? `<section class="sec ${cls}"><div class="wrap two"><div class="stick">${H2(title)}${more}</div><div>${faqBlock(qa)}</div></div></section>` : "");
// every service, part by part, down the line
const partsList = (detail = false, short = !detail) => `<ol class="parts">${stages.map((s) => `<li class="part" id="${s.key}">${NODE}<div class="part-h"><h3 class="h-mid">${esc(s.name)}</h3><p class="moment">${esc(s.moment)}</p><p class="about">${esc(s.about)}</p></div>
${photo(s.photo, { sizes: "(max-width:699px) 62vw, (max-width:899px) 90vw, 46vw", cls: "drift", alt: "" })}<ul class="svc${short ? " short" : ""}">${services.filter((x) => x.group === s.key).map((x) => `<li><a href="/services/${x.slug}/"><b>${esc(x.name)}</b><span>${esc(x.short)}${detail ? `<br><span class="fine">${esc(x.highlights.join(", "))}.</span>` : ""}</span>${I.next}</a></li>`).join("")}</ul></li>`).join("")}</ol>`;
// the solutions as a list: name and what it does in one sentence
const solList = (list) => `<ul class="svc sols">${list.map((x) => (x.page ? `<li><a href="${solUrl(x)}"><b>${esc(x.title)}</b><span>${esc(x.lead || x.summary)}</span>${I.next}</a></li>` : `<li><div><b>${esc(x.title)}</b><span>${esc(x.industry)}</span></div></li>`)).join("")}</ul>`;
// home page: the list, and beside it (on a phone: above it) the place each one is made for, with its screen as it looks on a phone. The scene follows
// the scrolling, or the pointer (site.js).
const solIndex = () => {
  const all = solGroups.flatMap((g) => g.list);
  return `<div class="solx" data-solx><div class="solx-list">${solGroups.map((g) => `<section><h3>${esc(g.name)}</h3><ul>${g.list.map((x) => `<li><a href="${x.page ? solUrl(x) : "/solutions/"}" data-n="${all.indexOf(x) + 1}"${all[0] === x ? ' class="on"' : ""}><b>${esc(x.name)}</b><span>${esc(x.lead || x.industry)}</span></a></li>`).join("")}</ul></section>`).join("")}</div>
<div class="solx-view" aria-hidden="true"><div>${all.map((x, i) => `<div class="scene${i ? "" : " on"}">${x.image ? `<span class="ph"><img src="${esc(x.image)}" alt="" loading="lazy" decoding="async"></span>` : photo(sceneOf(x), { sizes: "(max-width:999px) 60vw, 62vw", alt: "" })}${x.screen && !x.image ? screen(x.screen) : ""}</div>`).join("")}</div></div></div>`;
};
const whyList = () => `<div class="why-h" aria-hidden="true"><span>Reason</span><span>What it means for you</span><span>You can check it</span></div><ul class="why">${why.map((r) => `<li><h3>${esc(r.title)}</h3><p>${esc(r.text)}</p><p class="chk">${esc(r.proof)}<br><a class="link" href="${r.link[0]}">${esc(r.link[1])}</a></p></li>`).join("")}</ul>`;
const cmpTable = (rows, [a, b, c], cls = "") => `<div class="cmp${cls ? ` ${cls}` : ""}"><table><thead><tr><th scope="col">${a || '<span class="sr">Subject</span>'}</th><th scope="col">${b}</th><th scope="col">${c}</th></tr></thead><tbody>${rows.map((r) => `<tr><th scope="row">${esc(r[0])}</th><td data-l="${b}">${esc(r[1])}</td><td data-l="${c}">${esc(r[2])}</td></tr>`).join("")}</tbody></table></div>`;
const stepsBlock = (list = steps) => `<ol class="steps">${list.map((s) => `<li class="step"><span class="when">${esc(s.when)}</span><h3>${esc(s.title)}</h3><p>${esc(s.text)}</p><div class="get"><span>You receive</span><p>${esc(s.get)}</p></div></li>`).join("")}</ol>`;
const LANGS = ["தமிழ்", "हिन्दी", "తెలుగు", "ಕನ್ನಡ", "മലയാളം", "मराठी", "বাংলা", "ગુજરાતી", "ਪੰਜਾਬੀ", "ଓଡ଼ିଆ", "অসমীয়া", "اردو", "English"];
const certStrip = () => (certs.length ? `<div class="certs"><h3 class="h-sm">Certifications and partnerships</h3><ul>${certs.map((c) => {
  const inner = c.logo ? `<img src="${esc(file(c.logo))}" alt="${esc(c.name)}" loading="lazy">` : `<b>${esc(c.name)}</b>`;
  return `<li title="${esc(c.name)}">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${inner}</a>` : inner}</li>`;
}).join("")}</ul></div>` : "");
const quoteBlock = () => (testimonials.length ? `<div class="quotes">${testimonials.map((t) => `<figure class="quote"><blockquote>${esc(t.quote)}</blockquote>${t.role || t.business ? `<figcaption>${t.role ? `<b>${esc(t.role)}</b>` : ""}${esc(t.business || "")}</figcaption>` : ""}</figure>`).join("")}</div>` : "");
const quoteSec = (cls = "") => (testimonials.length ? `<section class="sec ${cls}"><div class="wrap">${head("What clients say")}${quoteBlock()}</div></section>` : "");
const mapsUrl = (l) => l.map_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([C.name, l.address.replace(/\n/g, ", "), l.city, l.country].filter(Boolean).join(", "))}`;
const officesBlock = (cls = "") => (locations.length ? `<section class="sec ${cls}" id="offices"><div class="wrap">${head(locations.length > 1 ? "Our offices" : "Our office")}
<div class="offices">${locations.map((l) => `<article class="office"><h3>${esc(l.name)}${l.hq ? '<span class="hq">Head office</span>' : ""}</h3>
<address>${esc(l.address).replace(/\n/g, "<br>")}${l.city || l.country ? `<br>${esc([l.city, l.country].filter(Boolean).join(", "))}` : ""}</address>
${l.phone ? `<a class="o" href="tel:${esc(l.phone.replace(/[^\d+]/g, ""))}">${esc(l.phone)}</a>` : ""}${l.email ? `<a class="o" href="mailto:${esc(l.email)}">${esc(l.email)}</a>` : ""}${l.hours ? `<span class="o">${esc(l.hours)}</span>` : ""}<p style="margin-top:10px"><a class="link" href="${esc(mapsUrl(l))}" target="_blank" rel="noopener">Directions</a></p></article>`).join("")}</div></div></section>` : "");
const teamGrid = () => (team.length ? `<div class="team">${team.map((p) => `<article class="person">${p.photo ? `<img src="${esc(file(p.photo))}" alt="${esc(p.name)}" loading="lazy">` : `<span class="mono" aria-hidden="true">${initials(p.name)}</span>`}<h3 class="h-sm">${esc(p.name)}</h3><p class="muted">${esc(p.role)}</p>${p.bio ? `<p style="margin-top:8px">${esc(p.bio)}</p>` : ""}${p.linkedin ? `<p style="margin-top:8px"><a class="link" href="${esc(p.linkedin)}" target="_blank" rel="noopener">LinkedIn</a></p>` : ""}</article>`).join("")}</div>` : "");
const artPhoto = (a, opt = {}) => (a.image ? `<span class="ph"><img src="${esc(file(a.image))}" alt="" loading="lazy" decoding="async"></span>` : photo(photoOf[a.slug] || "desk", { alt: "", ...opt }));
const postRows = (list) => `<div class="posts">${list.map((a) => `<article class="post">${artPhoto(a, { sizes: "(max-width:899px) 34vw, 24vw" })}<div><time datetime="${a.date}">${fmtDate(a.date)}</time><h3><a href="/insights/${a.slug}/">${esc(a.title)}</a></h3></div><p>${esc(a.summary)}</p></article>`).join("")}</div>`;
const CLOCKS = [["India", "Asia/Kolkata"], ...markets.filter((m) => m.tz !== "Asia/Kolkata").map((m) => [m.city, m.tz])];
const clocks = () => `<div class="clocks">${CLOCKS.map(([n, z]) => `<div class="clock" data-tz="${z}"><b>--:--</b><span>${esc(n)}</span></div>`).join("")}</div>`;
const quizBlock = (id) => `<div class="quiz" data-quiz="${id}">
<div class="qz-top"><div class="qz-bar" aria-hidden="true"><i style="width:0"></i></div><span class="qz-count">1 of ${quiz.length}</span></div>
<div class="qz-body"><p class="qz-q">${esc(quiz[0].q)}</p><div class="qz-opts">${quiz[0].a.map(([l]) => `<button type="button">${esc(l)}</button>`).join("")}</div></div>
<script type="application/json" class="qz-data">${JSON.stringify(quiz)}</script>
</div>`;
const speedBlock = () => `<div class="speed" data-speed>
<form class="inline-form sp-form" novalidate><label class="sr" for="sp-url">Website address</label><input id="sp-url" name="url" type="url" inputmode="url" autocomplete="url" placeholder="yourbrand.com" required><button class="btn" type="submit">Test my website</button></form>
<p class="fine" style="margin-top:14px">It takes 15 to 40 seconds and uses Google PageSpeed Insights. Nothing is stored unless you ask for the list of fixes.</p>
<div class="sp-out" aria-live="polite"></div>
</div>`;
// AI first: what AI does and what people do at every part of the line
const aiStations = () => `<ol class="line ai4">${stages.map((s) => `<li class="stn">${NODE}<h3>${esc(s.name)}</h3><div><b class="by">AI</b><p>${esc(aiSteps[s.key][0])}</p></div><div><b class="by man">People</b><p>${esc(aiSteps[s.key][1])}</p></div></li>`).join("")}</ol>`;
// … and service by service
const aiParts = () => `<ol class="parts">${stages.map((s) => `<li class="part">${NODE}<div class="part-h"><h3 class="h-mid">${esc(s.name)}</h3><p class="moment">${esc(s.moment)}</p></div>
<ul class="aiw">${services.filter((x) => x.group === s.key).map((x) => `<li><h4><a href="/services/${x.slug}/">${esc(x.name)}</a></h4><p><b class="by">AI</b> ${esc(aiWork[x.slug][0])}</p><p><b class="by man">People</b> ${esc(aiWork[x.slug][1])}</p></li>`).join("")}</ul></li>`).join("")}</ol>`;
// example conversations, one at a time: radio buttons, so that they work without a script
const talkbox = (d) => `<div class="talkbox"><div class="talkbox-h"><b>${esc(d.who)}</b><small>${esc(d.where)}</small></div>
<ol>${d.talk.map(([w, t, en], i) => (w === "ev" ? `<li class="ev" style="--i:${i}">${esc(t)}</li>` : `<li class="${w}" style="--i:${i}"><span class="sr">${w === "in" ? d.asks || "Customer" : "Assistant"}: </span><span${d.lang === "en" ? "" : ` lang="${d.lang}"`}>${esc(t)}</span>${en ? `<small>${esc(en)}</small>` : ""}</li>`)).join("")}</ol>
<p class="crm" style="--i:${d.talk.length}"><b>${esc(d.end[0])}</b><span>${esc(d.end[1])}</span></p></div>`;
const demoBlock = (id) => `<fieldset class="demo"><legend class="sr">Example conversations</legend>${demos.map((d, i) => `<input class="sr" type="radio" name="${id}" id="${id}-${d.key}"${i ? "" : " checked"}>`).join("")}
<div class="demo-tabs">${demos.map((d) => `<label for="${id}-${d.key}">${esc(d.tab)}</label>`).join("")}</div>
<div class="stage">${photo("table", { sizes: "(max-width:699px) 62vw, (max-width:899px) 100vw, 60vw", alt: "" })}<div class="demo-all">${demos.map(talkbox).join("")}</div></div>
<p class="cap">Example conversations. Lines with a dot show what runs in the background.</p></fieldset>`;
const runsTable = (n = aiRuns.length) => cmpTable(aiRuns.slice(0, n), ["When this happens", "This runs by itself", "Your team"], n < aiRuns.length ? "runs few" : "runs");
const kindsList = () => `<div class="why-h" aria-hidden="true"><span>Where</span><span>What it does there</span><span>Good for</span></div><ul class="why">${aiKinds.map(([h, t, g]) => `<li><h3>${esc(h)}</h3><p>${esc(t)}</p><p class="chk"><span class="lab">Good for: </span>${esc(g)}</p></li>`).join("")}</ul>`;
// one enquiry, followed from the advertisement to the payment
const traceBlock = () => `<ol class="trace">${aiTrace.map(([key, list]) => `<li class="tr-part"><h3>${esc(stageBy[key].moment)}</h3><ol>${list.map(([when, what, who]) => `<li class="${who}">${NODE}<span class="when">${esc(when)}</span><p>${esc(what)}</p><span class="by${who === "auto" ? "" : " man"}">${who === "auto" ? "By itself" : "A person"}</span></li>`).join("")}</ol></li>`).join("")}</ol>`;
const seeAi = () => aiSee.filter(([, , , slug]) => !slug || shown(slug)).filter(([, , [to]]) => to !== "chat" || CHAT.enabled);

// ---------- pages ----------
const pages = [];
const add = (p, html) => pages.push([p, html]);

// home: who we are and the line, the solutions, AI first (what it means, chatbots, automation), what we do, why us, how we work
const facts = proof.length >= 3 ? proof.slice(0, 4).map((p) => [p.value, p.label])
  : [["Since 2020", "One team for marketing and software"], [track, "Built and delivered"], [`${LANGS.length} languages`, "Understood by the assistants we build"], ["One working day", "Until a specialist answers you"]];
// on each scene a small card: what the system notes at that moment. The four tell one story with sample data.
const record = ({ record: r }) => (Array.isArray(r)
  ? `<figure class="rec" role="img" aria-label="Example: ${esc(r.join(". "))}" data-nosnippet><b>${esc(r[0])}</b><i>${esc(r[1])}</i><span>${esc(r[2])}</span></figure>`
  : `<figure class="rec talk" role="img" aria-label="Example: a customer asks, ${esc(r.ask)} The assistant answers: ${esc(r.answer)}" data-nosnippet><span class="in">${esc(r.ask)}</span><span class="out"><span class="dots"><i></i><i></i><i></i></span><span>${esc(r.answer)}</span></span></figure>`);
const heroLine = () => `<ol class="line strip" tabindex="-1">${stages.map((s, k) => `<li class="stn" style="--k:${k}">${photo(s.scene, { sizes: "(max-width:699px) 62vw, 37vw", first: k === 0 })}${record(s)}${NODE}<div class="stn-h"><h2><a href="/services/#${s.key}">${esc(s.moment)}</a></h2><span>${esc(s.name)}</span></div></li>`).join("")}</ol>`;
const homeFaq = faqs.slice(0, 9);
add("/", layout({ path: "/", fullTitle: `${C.name}: ${WHAT}`, og: "home", title: `An ${WHAT}`,
  desc: "AI chatbots and automation, marketing, websites, online stores and ERP software from one AI-first team in India. From the first click to the final invoice.",
  ld: [faqLd(homeFaq)], body: `
<section class="hero" aria-labelledby="h">
<h1 id="h" class="h-hero">An ${WHAT}</h1>
<p class="lead">From the first click to the final invoice, dotindot brings customers to your business and builds the systems that serve them. AI drafts, answers, checks and reports. People plan, approve and are responsible for the result.</p>
<div class="btns"><a class="btn" href="/free-audit/">Request a free audit</a><a class="btn ghost" href="/solutions/">See the solutions</a></div>
${heroLine()}
<div class="hero-end"><p class="cap">The cards show sample data: one lamp, from the first post to the invoice.</p>
<ul class="facts">${facts.map(([a, b]) => `<li><b>${esc(a)}</b>${esc(b)}</li>`).join("")}</ul></div>
</section>

${solutions.length ? `<section class="sec mist" id="solutions"><div class="wrap">
${head("Solutions we build", PG.solutions_intro ? esc(PG.solutions_intro) : 'Business systems, online stores and AI assistants, each fitted to the way your company works.', more("/solutions/", "All solutions, and what they are built with"))}
${solIndex()}
</div></section>` : ""}

<section class="sec" id="ai-first"><div class="wrap">
${head("AI first, people in charge", "For every task we ask what AI can do well and what has to stay with a person. This is how the work is divided at each step.", more("/ai-first/", "What AI-first means"))}
${aiStations()}
</div></section>

<section class="sec mist" id="ai-chatbots"><div class="wrap two"><div class="stick">${H2("AI chatbots that answer your customers")}<p class="lead gap">On WhatsApp, Instagram, your website and in your customer login. They answer within seconds from information you approved, and call a person when one is needed.</p>
<div style="margin-top:22px">${ticks(["Understands text and voice messages, and answers in the customer's language", "Asks the right questions and passes on buyers who are ready", "Books calls, visits and appointments in your calendar", "Looks up orders, stock and bills in your system", "Hands over to your team with the whole conversation"])}</div>
<div class="btns" style="margin-top:28px"><a class="btn" href="/services/ai-chatbots/">About AI chatbots</a>${CHAT.enabled ? '<button class="btn ghost" type="button" data-chat>Try our assistant</button>' : ""}</div></div>
<div>${demoBlock("demo")}</div></div></section>

${band("embroidery", { alt: "" })}
<section class="sec" id="ai-automation"><div class="wrap">
${head("Automation for the work behind it", "Follow-ups, documents, reminders and reports run by themselves. A person decides wherever money or a promise is involved.", more("/services/ai-automation/", "About AI automation"))}
${runsTable(5)}
</div></section>

<section class="sec mist" id="services"><div class="wrap">
${head("What we do", `${Up(COUNT)} services in four parts, in the order your customer meets them. Take the one you need, or let one team look after the whole line.`, more("/services/", "All services on one page"))}
${partsList()}
</div></section>

<section class="sec" id="why"><div class="wrap">
${head("Why dotindot", "Six reasons, each with something you can check.", more("/why-dotindot/", "Compare with several vendors"))}
${whyList()}
${certStrip()}
</div></section>

${band("drawings", { alt: "" })}
<section class="sec mist" id="how"><div class="wrap">
${head("How we work", "Four steps. You know the price before we start, and you approve everything before it goes live.", more("/process/", "Read more about how we work"))}
${stepsBlock()}
</div></section>
${quoteSec()}
<section class="sec wide-only"><div class="wrap">
${head("Insights", "Practical advice on advertising, Google, AI and websites.", more("/insights/", "All articles"))}
${postRows(insights.slice(0, 3))}
</div></section>
${faqSec("Questions we are asked", homeFaq, "rule", '<p class="lead gap">If yours is not here, <a href="/contact/">ask us</a>.</p>')}
${talk("home", { cls: "mist" })}` }));

// what we do: every service part by part, objectives → service, terms explained
const needList = () => `<ul class="rows">${needs.filter(([, slug]) => svcBy[slug]).map(([q, slug]) => `<li class="need"><span>${esc(q)}</span><b><a href="/services/${slug}/">${esc(svcBy[slug].name)}</a></b></li>`).join("")}
<li class="need"><span>Not sure where to start</span><b><a href="/free-audit/">Request a free audit</a></b></li></ul>`;
add("/services/", layout({ path: "/services/", title: "What we do", fullTitle: `Services: marketing, websites, e-commerce, AI and ERP | ${C.name}`, og: "services",
  desc: `${Up(COUNT)} services in four parts: marketing and content, e-commerce and websites, AI chatbots and automation, and ERP and business software. One by one or together.`,
  crumbs: [["Home", "/"], ["What we do", "/services/"]],
  ld: [crumbsLd([["Home", "/"], ["What we do", "/services/"]]), { "@context": "https://schema.org", "@type": "ItemList", name: "Services", itemListElement: services.map((x, i) => ({ "@type": "ListItem", position: i + 1, url: abs(`/services/${x.slug}/`), name: x.name })) }],
  body: `${phead({ h: "What we do", lead: `${Up(COUNT)} services in four parts, in the order your customer meets them. Each can be taken on its own, with a fixed quotation. Together they form one line, from the first click to the final invoice.`, trail: [["What we do"]] })}
<section class="sec tight rule"><div class="wrap"><h2 class="sr">Our ${COUNT} services</h2>${partsList(true)}</div></section>
<section class="sec mist" id="pick"><div class="wrap">${head("Find the right service", "Start from what you want to achieve.")}${needList()}</div></section>
<section class="sec" id="words"><div class="wrap">${head("Terms explained", "Words that appear in our proposals and reports.")}<dl class="rows">${glossary.map(([w, d]) => `<div><dt>${esc(w)}</dt><dd>${esc(d)}</dd></div>`).join("")}</dl></div></section>
${faqSec("Common questions", faqOf(/everything/, /cost/, /contract/, /working\?$/, /chatbot/, /automated/), "rule")}
${talk("services", { cls: "mist", title: "Request a quotation", text: "Tell us what you need. A specialist replies within one working day with questions or, where the scope is clear, with a fixed quotation." })}` }));

// a service: what it is, how it runs, what you get, what we need, when it fits, the solutions it belongs to, questions. The two AI services say more.
const FLOW = { "ai-chatbots": ["demo", "kinds", "choice", "inbox", "build", "give", "fit", "safe", "sols", "ask", "with"], "ai-automation": ["runs", "teams", "morning", "build", "give", "fit", "safe", "sols", "ask", "with"] };
services.forEach((s) => {
  const mine = solFor(s.slug), [key, title, text] = showcase[s.slug] || [];
  const seen = title ? { screen: key } : mine.find((x) => x.slug === key && (x.screen || x.image)) || mine.find((x) => x.screen || x.image);
  const trail = [["Home", "/"], ["What we do", "/services/"], [s.name, `/services/${s.slug}/`]];
  const others = (pairs[s.slug] || []).map((x) => svcBy[x]).filter(Boolean);
  let n = 0;
  const sec = (x = "") => `sec ${n++ % 2 ? "" : "mist"} ${x}`.trim().replace(/\s+/g, " ");
  const pair = (h1, b1, h2, b2) => `<section class="${sec()}"><div class="wrap two even"><div>${H2(h1, "h-mid")}<div style="margin-top:14px">${b1}</div></div><div>${H2(h2, "h-mid")}<div style="margin-top:14px">${b2}</div></div></div></section>`;
  const parts = {
    how: () => `<section class="${sec()}"><div class="wrap">${H2("How it runs")}
<ol class="steps three" style="margin-top:36px">${s.flow.map(([h, t], i) => `<li class="step"><span class="when">Step ${i + 1}</span><h3>${esc(h)}</h3><p>${esc(Up(t))}.</p></li>`).join("")}</ol>
<div class="note" style="margin-top:44px"><h3 class="h-sm">An example</h3><p>${esc(s.example)}</p></div></div></section>`,
    demo: () => `<section class="${sec()}"><div class="wrap two even"><div class="stick">${H2("What a customer sees")}<p class="lead gap">The assistant answers within seconds, asks the right questions, books the next step and saves everything for your team. Choose one of the four examples.</p>
<p style="margin-top:20px">The assistants we build understand these ${LANGS.length} languages. Tamil, Hindi and the others may also be typed in English letters.</p>
<p class="langs" lang="mul">${LANGS.map((l) => `<span>${l}</span>`).join("")}</p>
${CHAT.enabled ? '<div class="btns" style="margin-top:28px"><button class="btn ghost" type="button" data-chat>Try Dot, the assistant on this website</button></div>' : ""}</div><div>${demoBlock("demo")}</div></div></section>`,
    kinds: () => `<section class="${sec()}"><div class="wrap">${head("Where an assistant can answer", "One assistant can work in several places. It knows the same answers everywhere.")}${kindsList()}</div></section>`,
    choice: () => `<section class="${sec()}"><div class="wrap">${head("Menu chatbot or AI assistant", "We build both, and often combine them: buttons where a tap is quicker, everyday words for the rest.")}${cmpTable(botChoice, ["", "Menu chatbot", "AI assistant"])}</div></section>`,
    inbox: () => `<section class="${sec("cut")}"><div class="wrap two flip side"><div>${H2("The inbox behind it")}<p class="lead gap">Your team sees every conversation in one place, on the computer and on the phone.</p>${ticks(["Conversations that need a person are marked and come first", "When somebody from your team writes, the assistant goes quiet", "New enquiries are saved as leads, with the advertisement they came from", "A conversation in Tamil or Hindi can be read in English"], "gap")}</div>
<div class="edge">${screen("whatsapp-assistant")}<p class="cap">${SAMPLE}</p></div></div></section>`,
    runs: () => `<section class="${sec()}"><div class="wrap">${head("What can run by itself", "Examples from sales, service, purchasing and accounts. Start with one, and add the next when it works.")}${runsTable()}</div></section>`,
    teams: () => `<section class="${sec()}"><div class="wrap">${head("Team by team", "What people no longer have to remember, copy or type.")}<div class="uc three">${aiTeams.map(([t, items]) => `<div><h3>${esc(t)}</h3>${ticks(items)}</div>`).join("")}</div>
<div class="note" style="margin-top:44px"><h3 class="h-sm">An example</h3><p>${esc(s.example)}</p></div></div></section>`,
    morning: () => `<section class="${sec("cut")}"><div class="wrap two flip side"><div>${H2("An example: the morning summary")}<p class="lead gap">An automation that owners notice on the first day. At eight o'clock yesterday is on the phone.</p>${ticks(["What came in, and what is overdue", "New enquiries and open quotations", "What was done overnight without anybody", "The few things that need a decision today"], "gap")}</div>
<div class="edge">${screen("summary")}<p class="cap">${SAMPLE}</p></div></div></section>`,
    build: () => `<section class="${sec()}"><div class="wrap">${head("How we build it", "Your team approves every step. The price is fixed before we start.")}<ol class="steps">${s.steps.map(([when, h, t]) => `<li class="step"><span class="when">${esc(when)}</span><h3>${esc(h)}</h3><p>${esc(t)}</p></li>`).join("")}</ol></div></section>`,
    give: () => pair("What you receive", ticks(s.gets), "What we need from you", ticks(s.needs)),
    fit: () => (s.nofit ? pair("When it fits", ticks(s.fit), "When we advise against it", ticks(s.nofit, "no")) : pair("When it fits", ticks(s.fit), "Timeline", `<dl class="sheet" style="margin-top:4px">${s.steps.map(([w, t]) => `<div><dt>${esc(w)}</dt><dd>${esc(t)}</dd></div>`).join("")}</dl>`)),
    safe: () => pair("Safeguards", `<dl class="sheet plain" style="margin-top:4px">${s.safety.map(([h, t]) => `<div><dt>${esc(h)}</dt><dd>${esc(t)}</dd></div>`).join("")}</dl>`, "Works with", `<ul class="tags" style="margin-top:6px">${s.integrations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`),
    month: () => (title ? `<section class="${sec("cut")}"><div class="wrap two flip side"><div>${H2(title)}<p class="lead gap">${esc(text)}</p></div><div class="edge">${view(seen)}<p class="cap">${SAMPLE}</p></div></div></section>` : ""),
    sols: () => (mine.length ? `<section class="${sec("cut")}"><div class="wrap">${head("Solutions in this field", "What we build with this service, described by what it does and what it is built with.", more("/solutions/", "All solutions"))}
<div class="two flip side"><div>${solList(mine)}</div>${seen && seen.slug ? `<div class="edge">${view(seen)}<p class="cap">${esc(seen.title)}. ${seen.image ? "" : SAMPLE}</p></div>` : ""}</div></div></section>` : ""),
    ask: () => `<section class="${sec()}"><div class="wrap two"><div class="stick">${H2("Questions")}</div><div>${faqBlock(s.faq)}
<details class="tech" style="margin-top:36px"><summary>For your IT or marketing team: the technical scope ${I.chev}</summary><div class="tech-b">${ticks(s.technical)}</div></details>
<p class="fine" style="margin-top:16px">Unfamiliar words are explained <a class="link" href="/services/#words">on the services page</a>.</p></div></div></section>`,
    with: () => `<section class="${sec()}"><div class="wrap">${H2("Goes well with", "h-mid")}<ul class="svc also">${others.map((o) => `<li><a href="/services/${o.slug}/"><b>${esc(o.name)}</b><span>${esc(o.short)}</span>${I.next}</a></li>`).join("")}</ul></div></section>`,
  };
  add(`/services/${s.slug}/`, layout({ path: `/services/${s.slug}/`, title: s.name, fullTitle: `${seoTitles[s.slug]} | ${C.name}`, desc: `${s.short} Fixed quotation after a free audit.`, og: `services-${s.slug}`, crumbs: trail,
    ld: [crumbsLd(trail), faqLd(s.faq), { "@context": "https://schema.org", "@type": "Service", name: s.name, alternateName: s.aka, serviceType: s.aka, description: s.plain, provider: { "@id": abs("/#org") }, areaServed: "Worldwide", url: abs(`/services/${s.slug}/`) }],
    body: `${phead({ h: s.name, lead: esc(s.promise), trail: [["What we do", "/services/"], [s.name]], btns: `<a class="btn" href="#talk">Request a quotation</a><a class="btn ghost" href="/free-audit/">Request a free audit</a>`, after: miniLine([s.group], "Where this service sits on the line"), pic: photoOf[s.slug] })}
<section class="sec rule"><div class="wrap two wide"><div>${H2("What it covers")}<p class="lead gap">${esc(s.plain)}</p><p class="fine" style="margin-top:20px">Also known as ${esc(s.aka)}.</p></div>
<div><h3 class="h-sm" style="margin-bottom:8px">In short</h3>${ticks(s.highlights)}</div></div></section>
${(FLOW[s.slug] || ["how", "month", "give", "fit", "sols", "ask", "with"]).map((k) => parts[k]()).filter(Boolean).join("\n")}
${talk(`service-${s.slug}`, { pre: s.slug, cls: n % 2 ? "rule" : "mist", title: "Request a quotation", text: `Tell us what you need and how you do it today. A specialist replies within one working day with questions or, where the scope is clear, with a fixed quotation.` })}` }));
});

// AI first: how the work is divided, what we build, where AI can be seen or tried, what we don't leave to it, how to start
const aiPageFaq = [...faqOf(/AI-first/), ...aiFaqs];
add("/ai-first/", layout({ path: "/ai-first/", title: "What AI-first means", fullTitle: `What AI-first means for your business | ${C.name}`, og: "ai-first",
  desc: "How AI and people share the work in each of our services, which chatbots and automations we build for companies, and what we never leave to AI.",
  crumbs: [["Home", "/"], ["AI-first", "/ai-first/"]], ld: [crumbsLd([["Home", "/"], ["AI-first", "/ai-first/"]]), faqLd(aiPageFaq)],
  body: `${phead({ h: "What AI-first means", lead: "For every task we ask first what AI can do well, and what has to stay with a person. You get work that is ready sooner and costs less, and somebody who answers for it.", trail: [["AI-first"]], btns: `<a class="btn" href="/free-audit/">Request a free audit</a>${CHAT.enabled ? '<button class="btn ghost" type="button" data-chat>Talk to our assistant</button>' : ""}` })}
${band("press", { first: true })}
<section class="sec tight"><div class="wrap"><h2 class="sr">What it means for you</h2><div class="vals four">${aiMeans.map(([h, t]) => `<div><h3>${esc(h)}</h3><p>${esc(t)}</p></div>`).join("")}</div></div></section>
<section class="sec mist" id="trace"><div class="wrap">${head("One enquiry, from the first click to the final invoice", "An example of how it can run at a solar installer. It shows how marketing, website, assistant and software work together, and where a person steps in.")}${traceBlock()}</div></section>
<section class="sec" id="build"><div class="wrap">${head("AI in your company", "We build it for you in two forms. They work on their own or together.")}
<div class="duo">${[["ai-chatbots", "They talk with your customers and your team: on WhatsApp, Instagram, your website, in the customer login and in your business software.", ["Customers ask the same questions every day", "Enquiries arrive in the evening and at weekends", "Your staff keep asking for prices, stock or rules"]],
    ["ai-automation", "It does the work behind the conversation: follow-ups, documents, reminders and reports, across the tools you already use.", ["Your team copies information from one tool into another", "Quotations and bills are followed up when somebody remembers", "Weekly reports take hours"]]].map(([slug, t, when]) => `<article><h3 class="h-mid">${esc(svcBy[slug].name)}</h3><p>${esc(t)}</p><p class="fine">A good choice when</p>${ticks(when)}<a class="btn ghost" href="/services/${slug}/">${slug === "ai-chatbots" ? "About AI chatbots" : "About AI automation"}</a></article>`).join("")}</div></div></section>
<section class="sec mist" id="divided"><div class="wrap">${head("How AI and people share the work", "Service by service: what AI does for you, and what our people do.")}${aiParts()}</div></section>
<section class="sec cut" id="proof"><div class="wrap">${head("Where you can see it", "One assistant you can try right here. The others are shown with sample data.")}
<div class="two flip side"><dl class="rows one">${seeAi().map(([h, t, [to, label]]) => `<div><dt>${esc(h)}</dt><dd>${esc(t)}<br>${to === "chat" ? `<button class="link" type="button" data-chat>${esc(label)}</button>` : `<a class="link" href="${to}">${esc(label)}</a>`}</dd></div>`).join("")}</dl><div class="edge">${screen("ai-access")}<p class="cap">AI access to business software. ${SAMPLE}</p></div></div></div></section>
<section class="sec mist" id="rules"><div class="wrap two even"><div>${H2("What we don't leave to AI", "h-mid")}<div style="margin-top:14px">${ticks(aiNever, "no")}</div></div><div>${H2("How we protect your data", "h-mid")}<dl class="sheet plain" style="margin-top:18px">${aiData.map(([h, t]) => `<div><dt>${esc(h)}</dt><dd>${esc(t)}</dd></div>`).join("")}</dl></div></div></section>
<section class="sec" id="start"><div class="wrap">${head("How to start", "Start small, with one task that pays off.")}${stepsBlock(aiStart)}</div></section>
${faqSec("Questions about AI", aiPageFaq, "mist")}
${talk("ai-first", { title: "Where would AI help you?", text: "Tell us what costs your team the most time, or which customers wait too long for an answer. A specialist replies within one working day, and the first review is free." })}` }));

// solutions: all of them with their screens, what they are built with, then a page for each
const solFaq = faqOf(/Which clients/, /take everything/, /cost/, /How long have/);
const tile = (x, cls = "") => `<article class="tile${cls ? " " + cls : ""}"><div class="tile-t"><h3 class="h-mid">${x.page ? `<a href="${solUrl(x)}">${esc(x.title)}</a>` : esc(x.title)}</h3><p>${esc(x.lead || x.summary)}</p>${x.industry ? `<p class="fine">${esc(x.industry)}</p>` : ""}</div>${view(x) ? `<div class="tile-v">${stack(x, { sizes: "(max-width:699px) 62vw, (max-width:899px) 100vw, 52vw" })}</div>` : ticks(x.parts.map(([h]) => h).slice(0, 6))}</article>`;
add("/solutions/", layout({ path: "/solutions/", title: "Solutions", fullTitle: `Solutions: ERP, online stores, portals and AI assistants | ${C.name}`, og: "solutions",
  desc: "Business systems, online stores, customer logins and AI assistants: what each solution does, for whom it is made and what it is built with.",
  crumbs: [["Home", "/"], ["Solutions", "/solutions/"]], ld: [crumbsLd([["Home", "/"], ["Solutions", "/solutions/"]]), faqLd(solFaq), { "@context": "https://schema.org", "@type": "ItemList", name: "Solutions", itemListElement: solutions.filter((x) => x.page).map((x, i) => ({ "@type": "ListItem", position: i + 1, url: abs(solUrl(x)), name: x.title })) }],
  body: `${phead({ h: "Solutions", lead: esc(PG.solutions_intro || "Business systems, online stores and AI assistants, described by what they do and what they are built with. Each one is fitted to the way your company works."), trail: [["Solutions"]], btns: `<a class="btn" href="#talk">Request a quotation</a><a class="btn ghost" href="#technology">What they are built with</a>` })}
${solutions.length ? "" : '<section class="sec tight"><div class="wrap"><p class="lead">Ask us for examples from your field. A specialist replies within one working day.</p></div></section>'}
${solGroups.map((g) => `<section class="tiles-s" id="${g.key}"><div class="wrap">${head(g.name, esc(g.about))}</div><div class="tiles">${g.list.map((x, i) => tile(x, g.list.length % 2 && i === 0 ? "wide" : "")).join("")}</div></section>`).join("\n")}
${solutions.some((x) => x.screen) ? `<div class="wrap"><p class="cap" style="margin-top:20px">Example screens with sample data. People, companies and figures in them are invented.</p></div>` : ""}
<section class="sec" id="technology"><div class="wrap">${head("What they are built with", "Common, open technology that many developers know. The code, the data and the accounts are in your name.")}<dl class="rows pair">${technology.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl></div></section>
<section class="sec mist"><div class="wrap">${head("From the first talk to daily use", "Working parts one after the other, so that your team can use the first one while we build the next.")}<ol class="steps">${svcBy["custom-software"].steps.map(([when, t]) => `<li class="step"><h3>${esc(when)}</h3><p>${esc(t)}</p></li>`).join("")}</ol></div></section>
${quoteSec()}
${faqSec("Questions", solFaq)}
${talk("solutions", { cls: "mist", title: "Which one would help you?", text: "Tell us how it works in your company today and what should be different. A specialist replies within one working day." })}` }));
solutions.filter((x) => x.page).forEach((x) => {
  const trail = [["Home", "/"], ["Solutions", "/solutions/"], [x.title, solUrl(x)]], same = solutions.filter((y) => y !== x && y.page), first = svcBy[x.services[0]];
  const paired = (solPairs[x.slug] || []).map((v) => same.find((y) => y.slug === v)).filter(Boolean), others = [...paired, ...same.filter((y) => !paired.includes(y))].slice(0, 3);
  const factsOf = [["Made for", esc(x.industry)], ["Works with", esc(x.connects)], ["Built with", esc(x.tech)], ["Services", x.services.map((v) => `<a class="link" href="/services/${v}/">${esc(svcBy[v].name)}</a>`).join("<br>")]].filter(([, v]) => v);
  const pic = view(x) ? stack(x, { first: true }) : "", named = x.parts.filter(([, t]) => t), plain = x.parts.filter(([, t]) => !t).map(([h]) => h);
  let n = 0;
  const sec = () => `sec ${n++ % 2 ? "" : "mist"}`.trim();
  add(solUrl(x), layout({ path: solUrl(x), title: x.title, og: `solutions-${x.slug}`, kind: "solution", desc: [x.lead && x.industry ? `${x.lead} For ${x.industry[0].toLowerCase()}${x.industry.slice(1)}.` : "", x.lead, x.summary, x.title].find((d) => d && d.length <= 170) || x.lead || x.summary, crumbs: trail,
    ld: [crumbsLd(trail), { "@context": "https://schema.org", "@type": "Service", name: x.title, serviceType: x.title, description: [x.lead, x.summary].filter(Boolean).join(" "), provider: { "@id": abs("/#org") }, areaServed: "Worldwide", ...(x.industry ? { audience: { "@type": "BusinessAudience", audienceType: x.industry } } : {}), url: abs(solUrl(x)) }],
    body: `<section class="phead shead cut${pic ? "" : " bare"}"><div class="wrap">${crumbs([["Solutions", "/solutions/"], [x.title]])}<div class="side"><div>${H1(x.title)}${x.lead || x.summary ? `<p class="lead">${esc(x.lead || x.summary)}</p>` : ""}<div class="btns"><a class="btn" href="#talk">Request a quotation</a>${CHAT.enabled ? '<button class="btn ghost" type="button" data-chat>Ask our assistant</button>' : ""}</div></div>${pic ? `<div class="edge">${pic}${x.screen ? `<p class="cap">${SAMPLE}</p>` : ""}</div>` : ""}</div></div></section>
<section class="sec rule"><div class="wrap two"><div>${x.lead && x.summary ? `${H2("What it solves")}<p class="lead gap">${esc(x.summary)}</p>` : H2("In short")}</div><dl class="sheet">${factsOf.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl></div></section>
${x.parts.length ? `<section class="${sec()}"><div class="wrap">${head("What it does", "Take the parts you need. Others can follow later.")}${named.length ? `<div class="mods">${named.map(([h, t]) => `<div><h3>${esc(h)}</h3><p>${esc(t)}</p></div>`).join("")}</div>` : ""}${plain.length ? ticks(plain, "cols") : ""}</div></section>` : ""}
${first ? `<section class="${sec()}"><div class="wrap">${head("From the first talk to daily use", "The price is fixed before we start, and you approve every step.")}<ol class="steps">${first.steps.map((st) => `<li class="step"><h3>${esc(st[0])}</h3><p>${esc(st[st.length - 1])}</p></li>`).join("")}</ol></div></section>` : ""}
${others.length ? `<section class="${sec()}"><div class="wrap">${head("Goes well with", "", more("/solutions/", "All solutions"))}${solList(others)}</div></section>` : ""}
${talk(`solution-${x.slug}`, { cls: n % 2 ? "rule" : "mist", pre: x.services[0], title: "Request a quotation", text: "Tell us how it works in your company today and what should be different. A specialist replies within one working day." })}` }));
});

// why dotindot
const whyFaq = faqOf(/How long have/, /Which clients/, /AI-first/, /know that/, /everything/);
add("/why-dotindot/", layout({ path: "/why-dotindot/", title: "Why dotindot", fullTitle: `Why ${C.name}: one team from marketing to ERP, with proof | ${C.name}`.replace(` | ${C.name}`, ""), og: "why-dotindot",
  desc: "Six reasons to work with dotindot, each with something you can check: one team, AI in every service, open technology, a login of your own and clear terms.",
  crumbs: [["Home", "/"], ["Why dotindot", "/why-dotindot/"]], ld: [crumbsLd([["Home", "/"], ["Why dotindot", "/why-dotindot/"]]), faqLd(whyFaq)],
  body: `${phead({ h: "Why dotindot", lead: "Six reasons, each with something you can check. Any company can write a list of promises, so we say where you can look.", trail: [["Why dotindot"]] })}
${band("yarn", { first: true })}
<section class="sec tight"><div class="wrap"><h2 class="sr">Our six reasons</h2>${whyList()}${certStrip()}</div></section>
<section class="sec mist"><div class="wrap">${head("Several vendors or one team", "A growing company often ends up with an agency for ads, a freelancer for the website, a shop for the software and nobody for what lies between them.")}${cmpTable(compare, ["", "Several vendors", "dotindot"])}</div></section>
<section class="sec" id="ai"><div class="wrap">${head("AI first, people in charge", "AI does the groundwork at every step. People plan, approve and answer for the result.", more("/ai-first/", "What AI-first means"))}${aiStations()}</div></section>
${quoteSec()}
${faqSec("Questions", whyFaq, "rule")}
${talk("why", { cls: "mist" })}` }));

// how we work
const termFaq = faqOf(/cost/, /contract/, /know that/, /time zone/, /currenc/);
add("/process/", layout({ path: "/process/", title: "How we work", fullTitle: `How we work: audit, plan, build, grow | ${C.name}`, og: "process", desc: "Audit, plan, build, grow: what happens in each step, what you receive, our terms in short, and what we never do.",
  crumbs: [["Home", "/"], ["How we work", "/process/"]],
  ld: [crumbsLd([["Home", "/"], ["How we work", "/process/"]]), { "@context": "https://schema.org", "@type": "HowTo", name: "How dotindot runs an engagement", step: steps.map((x, i) => ({ "@type": "HowToStep", position: i + 1, name: x.title, text: `${x.text} ${x.get}` })) }, faqLd(termFaq)],
  body: `${phead({ h: "How we work", lead: "Four steps. You know the price before we start, you approve everything before it goes live, and you see the results as we see them.", trail: [["How we work"]] })}
${band("drawings", { first: true })}
<section class="sec tight"><div class="wrap"><h2 class="sr">The four steps</h2>${stepsBlock()}</div></section>
<section class="sec mist"><div class="wrap two"><div class="stick">${H2("Software and ERP projects")}<p class="lead gap">Software follows the same four steps, with working parts delivered one after the other.</p></div>
<dl class="rows">${svcBy["custom-software"].steps.map(([w, t]) => `<div><dt>${esc(w)}</dt><dd>${esc(t)}</dd></div>`).join("")}</dl></div></section>
<section class="sec"><div class="wrap two even"><div>${H2("What you get every month", "h-mid")}<div style="margin-top:14px">${ticks(monthly)}</div></div><div>${H2("What we never do", "h-mid")}<div style="margin-top:14px">${ticks(never, "no")}</div></div></div></section>
<section class="sec mist" id="terms"><div class="wrap two"><div class="stick">${H2("Our terms in short")}<p class="lead gap">The quotation states them in full, before any work starts.</p></div><dl class="sheet">${terms.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl></div></section>
<section class="sec"><div class="wrap two"><div class="stick">${H2("Who works on your account")}</div><dl class="rows">${roles.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl></div></section>
${faqSec("Questions about terms", termFaq, "rule")}
${talk("process", { cls: "mist" })}` }));

// about: a company profile
add("/about/", layout({ path: "/about/", title: "About us", fullTitle: `About ${C.name}, an ${WHAT}`, og: "about", desc: `An ${WHAT} based in India, working since 2020: marketing, websites, e-commerce, AI chatbots, automation and business software.`,
  crumbs: [["Home", "/"], ["About us", "/about/"]], ld: [crumbsLd([["Home", "/"], ["About us", "/about/"]])],
  body: `${phead({ h: "About dotindot", lead: `An ${WHAT}, working since 2020. We bring customers to companies and build the systems that serve them.`, trail: [["About us"]] })}
${band("studio", { first: true })}
<section class="sec tight"><div class="wrap two wide">
<div class="prose"><h2 class="h-sec" style="margin-top:0">Who we are</h2><p>Many growing companies work with four or five vendors: one for advertising, one for the website, one for social media, somebody for the software. Each does a part. Nobody owns the result.</p><p>We put these parts into one team. The people who plan a campaign work with the people who build the website it leads to, the assistant that answers the enquiry, and the system that turns the order into an invoice.</p><p>We work AI first. For every task we ask what AI can do well and what has to stay with a person, in each of our services and in the systems we build. <a class="link" href="/ai-first/">What AI-first means</a></p><p>The name comes from the same idea. Online, every company begins as one dot among millions. Our work is to make yours the one that customers notice, and then to connect everything that follows.</p></div>
<div><h2 class="h-sm" style="margin-bottom:12px">In short</h2><dl class="sheet"><div><dt>Company</dt><dd>${esc(C.name)}</dd></div><div><dt>Working since</dt><dd>2020</dd></div><div><dt>Based in</dt><dd>${esc(based)}</dd></div><div><dt>Field</dt><dd>Marketing, e-commerce, AI chatbots and automation, business software</dd></div><div><dt>Delivered</dt><dd>${esc(Up(trackSaid))}</dd></div><div><dt>Invoices in</dt><dd>${esc(CURS.join(", "))}</dd></div></dl></div>
</div></section>
<section class="sec mist"><div class="wrap two"><div class="stick">${H2("The team")}<p class="lead gap">Everyone is a specialist in their own field, and everyone is trained to work with AI.</p></div><dl class="rows">${roles.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl></div></section>
${team.length ? `<section class="sec"><div class="wrap">${head("People")}${teamGrid()}</div></section>` : ""}
<section class="sec"><div class="wrap">${head("What we hold ourselves to")}<div class="vals four">${values.map(([h, p]) => `<div><h3>${esc(h)}</h3><p>${esc(p)}</p></div>`).join("")}</div>${certStrip()}</div></section>
<section class="sec mist"><div class="wrap">${head("Industries we know", "We have built systems, websites and stores for companies in these fields.", more("/solutions/", "See the solutions"))}</div>
<div class="film"><ul>${industries.map((x) => `<li>${photo(industryPhotos[x] || "workshop", { sizes: "(max-width:899px) 76vw, 32vw", alt: "" })}<b>${esc(x)}</b></li>`).join("")}</ul></div></section>
<section class="sec"><div class="wrap two"><div class="stick">${H2("Tools we work with")}</div><ul class="tags">${tools.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div></section>
${officesBlock("rule")}
${talk("about", { cls: "mist", title: "Work with us" })}` }));

// contact
const contactFaq = faqOf(/based/, /time zone/, /currenc/, /cost/, /contract/);
add("/contact/", layout({ path: "/contact/", title: "Contact", fullTitle: `Contact ${C.name}: a specialist replies within one working day`, og: "contact", desc: "Call, write on WhatsApp or send the form. A specialist replies within one working day.",
  crumbs: [["Home", "/"], ["Contact", "/contact/"]], ld: [crumbsLd([["Home", "/"], ["Contact", "/contact/"]]), faqLd(contactFaq), { "@context": "https://schema.org", "@type": "ContactPage", url: abs("/contact/"), about: { "@id": abs("/#org") } },
    ...locations.map((l) => ({ "@context": "https://schema.org", "@type": "ProfessionalService", name: `${C.name}, ${l.name}`, parentOrganization: { "@id": abs("/#org") }, url: abs("/contact/"), image: abs("/assets/og.png"), address: postal(l), ...(l.phone ? { telephone: l.phone } : {}), ...(l.email ? { email: l.email } : {}) }))],
  body: `${phead({ h: "Contact", lead: "Call us, write on WhatsApp or send the form. A specialist replies within one working day.", trail: [["Contact"]], cls: "plain" })}
${talk("contact", { title: "Write to us", text: "A few lines are enough. If you already know the service, choose it in the form and it goes straight to the right person.", cls: "tight" })}
${band("table", { alt: "" })}
<section class="sec mist"><div class="wrap">${head("What happens next")}<ol class="steps three">${[["First", "Somebody reads it", "A specialist in the field you chose reads your message."], ["Within one working day", "You get an answer", "By phone, WhatsApp or email: a few questions, or a time for a call."], ["Before the call", "We prepare", "We look at your website, your visibility and your social media, so that the call is useful from the first minute."]].map(([w, h, t]) => `<li class="step"><span class="when">${w}</span><h3>${h}</h3><p>${t}</p></li>`).join("")}</ol></div></section>
${officesBlock()}
<section class="sec${locations.length ? " rule" : ""}"><div class="wrap">${head("Working across time zones", "Our day overlaps with Europe, the Gulf and Asia-Pacific. For the Americas we hold calls early or late in the day.")}${clocks()}</div></section>
${faqSec("Before you write", contactFaq, "rule")}` }));

// free audit
const auditFaq = [["Is the audit really free?", "Yes. No payment and no obligation. You keep the report whether or not you work with us."], ["What do you need from us?", "Your website, the social media accounts you use and, if you advertise, read-only access or a few screenshots. For software, half an hour with somebody who knows the daily work."], ["How long does it take?", "About five working days from the moment we have what we need. Then we go through the report with you in a 30-minute call."], ["Will you try to sell us something?", "We tell you what we would do. If you want us to do it, you get a fixed quotation. If not, the report is yours to use with anyone."]];
add("/free-audit/", layout({ path: "/free-audit/", title: "Free audit", fullTitle: `Free audit of your website, visibility, social media and ads | ${C.name}`, og: "free-audit", desc: "A free review of your website, your visibility on Google and in AI answers, your social media and your ads, with a written report and a 30-minute call. No obligation.",
  crumbs: [["Home", "/"], ["Free audit", "/free-audit/"]], ld: [crumbsLd([["Home", "/"], ["Free audit", "/free-audit/"]]), faqLd(auditFaq)],
  body: `${phead({ h: "Free audit", lead: "We look at how customers find you, what happens when they do, and where money is being lost. You receive a written report with the three changes we would make first, and you keep it either way.", trail: [["Free audit"]], cls: "plain" })}
<section class="sec tight"><div class="wrap two">
<div>${H2("What we look at", "h-mid")}<div style="margin-top:14px">${ticks(["Website: speed, phone version, and how easily a visitor becomes an enquiry", "Visibility: Google, Google Maps and AI assistants, and who is named instead of you", "Social media: growth, content, and what others in your field do better", "Advertising: tracking, wasted budget and tired ads", "Work in the office, if you are thinking about software: where enquiries, stock and invoices get stuck"])}</div>
<h2 class="h-mid" style="margin-top:36px">What you receive</h2><div style="margin-top:14px">${ticks(["A written report in plain language", "The three changes that would bring the most", "A 30-minute call in your time zone"])}</div></div>
<div>${H2("Request your audit", "h-mid")}<div style="margin-top:22px">${leadForm("free-audit", { button: "Request my free audit", website: true })}</div></div>
</div></section>
${band("desk", { alt: "" })}
${faqSec("Questions", auditFaq, "mist")}` }));

// insights
add("/insights/", layout({ path: "/insights/", title: "Insights", fullTitle: `Insights on advertising, SEO, AI search and websites | ${C.name}`, og: "insights", desc: "Practical advice on advertising, SEO, AI search, websites and automation from the dotindot team.",
  crumbs: [["Home", "/"], ["Insights", "/insights/"]],
  ld: [crumbsLd([["Home", "/"], ["Insights", "/insights/"]]), { "@context": "https://schema.org", "@type": "Blog", name: `${C.name} insights`, url: abs("/insights/"), publisher: { "@id": abs("/#org") }, blogPost: insights.map((x) => ({ "@type": "BlogPosting", headline: x.title, url: abs(`/insights/${x.slug}/`), datePublished: x.date })) }],
  body: `${phead({ h: "Insights", lead: "What we learn in our daily work, written so that you can use it: advertising, search, AI and websites.", trail: [["Insights"]], cls: "plain" })}
<section class="sec tight"><div class="wrap"><h2 class="sr">All articles</h2>${postRows(insights)}</div></section>
${talk("insights", { cls: "mist", title: "Would you like this done for you?" })}` }));
insights.forEach((a) => {
  const trail = [["Home", "/"], ["Insights", "/insights/"], [a.title, `/insights/${a.slug}/`]];
  const more = insights.filter((x) => x.slug !== a.slug).slice(0, 3);
  const shareImg = a.image ? file(a.image) : existsSync(join(ROOT, `assets/og/insights-${a.slug}.jpg`)) ? `/assets/og/insights-${a.slug}.jpg` : "/assets/og.png";
  add(`/insights/${a.slug}/`, layout({ path: `/insights/${a.slug}/`, title: a.title, fullTitle: a.seo_title || undefined, desc: a.seo_description || a.summary, type: "article", og: `insights-${a.slug}`, ogImage: a.image || "", crumbs: trail,
    ld: [crumbsLd(trail), { "@context": "https://schema.org", "@type": "BlogPosting", headline: a.title, description: a.summary, datePublished: a.date, dateModified: a.updated || a.date, author: { "@type": "Organization", name: C.name, url: abs("/") }, publisher: { "@id": abs("/#org") }, mainEntityOfPage: abs(`/insights/${a.slug}/`), image: abs(shareImg) }],
    body: `<article><section class="phead plain"><div class="wrap">${crumbs([["Insights", "/insights/"], [a.title]])}<div class="ph-t">${H1(a.title)}<div><p class="lead">${esc(a.summary)}</p><p class="meta">By the ${esc(C.name)} team, <time datetime="${a.date}">${fmtDate(a.date, true)}</time>. ${a.minutes} minute${a.minutes > 1 ? "s" : ""} to read.</p></div></div></div></section>
<div class="band low">${artPhoto(a, { cut: "w", first: true, cls: "drift" })}</div>
<section class="sec tight">${reading(mdHtml(a.body))}</section></article>
${more.length ? `<section class="sec mist"><div class="wrap">${head("More articles")}${postRows(more)}</div></section>` : ""}
${talk(`insight-${a.slug}`, { title: "Would you like this done for you?" })}` }));
});

// free tools
const toolLd = (name, url, desc) => ({ "@context": "https://schema.org", "@type": "WebApplication", name, url: abs(url), description: desc, applicationCategory: "BusinessApplication", operatingSystem: "Any (web browser)", isAccessibleForFree: true, offers: { "@type": "Offer", price: "0", priceCurrency: "USD" }, provider: { "@id": abs("/#org") } });
const speedFaq = [["What does the speed test measure?", "It runs Google's PageSpeed Insights on your page as a mid-range phone with a mobile connection. It reports speed, accessibility, good practice and search basics, and how long the main content takes to appear."],
  ["Why does my score change between tests?", "Networks and servers vary, so scores move by a few points. Look at the trend and at the largest problems, not at a single number."],
  ["What is a good score?", "90 or more is good. From 50 to 89 there is work to do. Below 50 you are likely to lose visitors and rankings."],
  ["Do you store my website address?", "Only if you ask us to send the list of fixes. Otherwise the test runs between your browser and Google."]];
add("/speed-test/", layout({ path: "/speed-test/", title: "Website speed test", fullTitle: `Free website speed test with Google PageSpeed | ${C.name}`, og: "speed-test",
  desc: "Test your website's speed for free with Google PageSpeed Insights: speed, search basics and accessibility on a phone, and a list of fixes if you want one.",
  crumbs: [["Home", "/"], ["Website speed test", "/speed-test/"]], ld: [crumbsLd([["Home", "/"], ["Website speed test", "/speed-test/"]]), toolLd("Website speed test", "/speed-test/", "Free mobile speed and SEO check with Google PageSpeed Insights."), faqLd(speedFaq)],
  body: `${phead({ h: "Website speed test", lead: "See how fast your website is on a phone. The test takes about half a minute, and you can ask for the list of fixes afterwards.", trail: [["Website speed test"]], cls: "plain" })}
<section class="sec tight"><div class="wrap">${speedBlock()}</div></section>
${faqSec("Good to know", speedFaq, "mist")}` }));
add("/growth-score/", layout({ path: "/growth-score/", title: "Marketing health check", fullTitle: `Marketing health check: six questions, one score | ${C.name}`, og: "growth-score",
  desc: "Six questions, a score out of 100 and the changes that would make the biggest difference to your marketing. Free, without signing up.",
  crumbs: [["Home", "/"], ["Marketing health check", "/growth-score/"]], ld: [crumbsLd([["Home", "/"], ["Marketing health check", "/growth-score/"]]), toolLd("Marketing health check", "/growth-score/", "Six questions about your marketing, with a score out of 100 and the most useful changes.")],
  body: `${phead({ h: "Marketing health check", lead: "Six questions, about one minute. You get a score out of 100 and the changes that would make the biggest difference.", trail: [["Marketing health check"]], cls: "plain" })}
<section class="sec tight"><div class="wrap">${quizBlock("page")}</div></section>
<section class="sec mist"><div class="wrap two"><div class="stick">${H2("What the score means")}</div><dl class="sheet"><div><dt>80 to 100</dt><dd>Strong foundations. What is left to gain is in the details.</dd></div><div><dt>50 to 79</dt><dd>Solid. A few changes would bring noticeably more enquiries.</dd></div><div><dt>Below 50</dt><dd>There is a lot to gain, and the first fixes are usually the quickest and cheapest.</dd></div></dl></div></section>
${talk("growth-score", { title: "Would you like a full plan?" })}` }));

// markets
const marketFaq = faqOf(/cost/, /contract/);
add("/markets/", layout({ path: "/markets/", title: "Markets", fullTitle: `Markets: UK, Europe, North America, the Gulf and Asia-Pacific | ${C.name}`, og: "markets",
  desc: "Set up to work with companies in the UK, Europe, North America, the Gulf and Asia-Pacific: in their working hours, their currency and by their market's rules.",
  crumbs: [["Home", "/"], ["Markets", "/markets/"]], ld: [crumbsLd([["Home", "/"], ["Markets", "/markets/"]])],
  body: `${phead({ h: "Markets", lead: "We are based in India and set up to work with companies abroad: calls in your working hours, quotations in your currency, and campaigns that follow your market's rules.", trail: [["Markets"]] })}
${band("containers", { first: true })}
<section class="sec tight"><div class="wrap"><div class="mk">${markets.map((m) => `<a href="/markets/${m.slug}/" data-tz="${m.tz}"><b>${esc(m.country)}</b><span>${m.cur}</span><span>${esc(m.city)}, now <span class="tm">--:--</span></span></a>`).join("")}</div></div></section>
${talk("markets", { cls: "mist" })}` }));
markets.forEach((m) => {
  const mfaq = m.faq.concat(marketFaq), trail = [["Home", "/"], ["Markets", "/markets/"], [m.country, `/markets/${m.slug}/`]];
  add(`/markets/${m.slug}/`, layout({ path: `/markets/${m.slug}/`, title: `Marketing and technology for companies in ${m.name}`, fullTitle: `Marketing and technology agency for ${m.name} | ${C.name}`, og: `markets-${m.slug}`,
    desc: `Marketing, websites, e-commerce, AI chatbots, automation and software for companies in ${m.name}, in your working hours and invoiced in ${m.cur}.`, crumbs: trail,
    ld: [crumbsLd(trail), faqLd(mfaq), { "@context": "https://schema.org", "@type": "Service", name: `Digital marketing for companies in ${m.country}`, serviceType: "Digital marketing", provider: { "@id": abs("/#org") }, areaServed: { "@type": "Country", name: m.country }, availableChannel: { "@type": "ServiceChannel", serviceUrl: abs(`/markets/${m.slug}/`) }, offers: { "@type": "Offer", priceCurrency: m.cur, description: `Fixed quotations in ${m.cur}` } }],
    body: `${phead({ h: `For companies in ${m.name}`, lead: `Marketing, websites, e-commerce, AI chatbots, automation and software, in your working hours and invoiced in ${m.cur}.`, trail: [["Markets", "/markets/"], [m.country]], btns: `<a class="btn" href="#talk">Contact us</a><a class="btn ghost" href="/free-audit/">Request a free audit</a>`, pic: "containers" })}
<section class="sec"><div class="wrap two even">
<div>${H2(m.slug === "india" ? "Same time zone" : "Working hours", "h-mid")}<p style="margin-top:14px">${esc(m.overlap)}</p>${m.slug === "india" ? "" : `<div class="clocks pair" style="margin-top:28px"><div class="clock" data-tz="${m.tz}"><b>--:--</b><span>${esc(m.city)}</span></div><div class="clock" data-tz="Asia/Kolkata"><b>--:--</b><span>India</span></div></div>`}</div>
<div>${H2(`What we plan for in ${m.name}`, "h-mid")}<dl class="sheet" style="margin-top:18px">${[["Channels", m.platforms], ["Rules", m.rules], ["Search", m.search], ["Invoices", `Fixed quotations and invoices in ${m.cur}`]].map(([k, v]) => `<div><dt>${k}</dt><dd style="font-weight:400;color:var(--text)">${esc(v)}</dd></div>`).join("")}</dl></div>
</div></section>
<section class="sec mist"><div class="wrap">${head("What we do", "Take one service or several. Everything reports into the same client login.")}${partsList()}</div></section>
${solutions.length ? `<section class="sec"><div class="wrap">${head("Solutions we build", "Business systems, online stores and AI assistants, in the language and currency of your market.", more("/solutions/", "All solutions"))}${solList(solutions)}</div></section>` : ""}
${faqSec(`Questions from ${m.name}`, mfaq, "rule")}
${talk(`market-${m.slug}`, { cls: "mist" })}` }));
});

// careers: open jobs from HR → Hiring in the app (content.json "jobs"). Until the app has published a job list,
// the roles that were on the page before stay as they were (applications by email).
const JOBS = Array.isArray(X.jobs) ? X.jobs.filter((j) => j && j.slug && j.title) : null;
const EXPERIENCE = ["Fresher", "Under 1 year", "1–2 years", "3–5 years", "6–10 years", "10+ years"];
const CUR_SIGN = { INR: "₹", USD: "$", GBP: "£", EUR: "€", AED: "AED ", SGD: "S$", AUD: "A$", CAD: "C$" };
const salaryText = (x) => {
  if (!x || !(x.min || x.max)) return "";
  const f = (n) => (CUR_SIGN[x.currency] || `${x.currency} `) + Number(n).toLocaleString(x.currency === "INR" ? "en-IN" : "en-US");
  return `${x.min && x.max && x.min !== x.max ? `${f(x.min)} – ${f(x.max)}` : f(x.min || x.max)} a ${x.period === "year" ? "year" : "month"}`;
};
const jobFacts = (j) => [j.location || (j.work_mode === "remote" ? "Remote" : ""), j.work_mode !== "remote" ? j.work_mode_label : "", j.type_label].filter(Boolean);
const EMP_TYPE = { full_time: "FULL_TIME", part_time: "PART_TIME", contract: "CONTRACTOR", intern: "INTERN" };
const jobLd = (j, url) => ({
  "@context": "https://schema.org", "@type": "JobPosting", title: j.title, description: mdHtml(j.description || j.summary), identifier: { "@type": "PropertyValue", name: C.name, value: j.id },
  datePosted: j.posted || today, ...(j.closes_on ? { validThrough: `${j.closes_on}T23:59:59+05:30` } : {}), employmentType: EMP_TYPE[j.type] || "FULL_TIME",
  hiringOrganization: { "@type": "Organization", name: C.name, sameAs: abs("/"), logo: abs("/assets/icon-512.png") }, directApply: true, url,
  ...(j.work_mode === "remote"
    ? { jobLocationType: "TELECOMMUTE", applicantLocationRequirements: { "@type": "Country", name: j.country || "India" } }
    : { jobLocation: { "@type": "Place", address: { "@type": "PostalAddress", ...(j.city ? { addressLocality: j.city } : j.location ? { addressLocality: j.location.split(",")[0].trim() } : {}), ...(j.region ? { addressRegion: j.region } : {}), addressCountry: j.country || "India" } } }),
  ...(j.salary && (j.salary.min || j.salary.max) ? { baseSalary: { "@type": "MonetaryAmount", currency: j.salary.currency, value: { "@type": "QuantitativeValue", ...(j.salary.min ? { minValue: j.salary.min } : {}), ...(j.salary.max ? { maxValue: j.salary.max } : {}), unitText: j.salary.period === "year" ? "YEAR" : "MONTH" } } } : {}),
  ...(j.skills?.length ? { skills: j.skills.join(", ") } : {}), ...(j.experience ? { experienceRequirements: j.experience } : {}),
});
const clip = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>';
const applyForm = (job) => `<form class="form apply" data-apply action="/api/careers/apply" method="post" enctype="multipart/form-data" novalidate>
<input type="hidden" name="job_id" value="${job ? esc(job.id) : "general"}"><input type="hidden" name="page" value="">
<label>Full name<input name="name" autocomplete="name" required maxlength="80"></label>
<label>Email<input name="email" type="email" inputmode="email" autocomplete="email" required maxlength="120"></label>
<label>Phone or WhatsApp<input name="phone" type="tel" inputmode="tel" autocomplete="tel" required maxlength="30" placeholder="With country code, e.g. +91"></label>
<label><span>City <small>(optional)</small></span><input name="city" autocomplete="address-level2" maxlength="60"></label>
<label><span>Experience</span><select name="experience"><option value="">Choose</option>${EXPERIENCE.map((o) => `<option>${o}</option>`).join("")}</select></label>
<label><span>LinkedIn or portfolio <small>(optional)</small></span><input name="link" inputmode="url" maxlength="300" placeholder="linkedin.com/in/yourname"></label>
<label class="full"><span>${job ? "Why this role?" : "What would you like to do here?"} <small>(optional)</small></span><textarea name="note" rows="4" maxlength="3000"></textarea></label>
<div class="full cv-field"><span class="cv-l">Your CV</span><label class="drop"><input type="file" name="cv" accept=".pdf,.doc,.docx,application/pdf,application/msword,application/vnd.openxmlformats-officedocument.wordprocessingml.document" required><span class="drop-i">${clip}</span><span class="drop-t"><b>Attach your CV</b><small>PDF or Word, up to 5 MB</small></span></label></div>
<label class="full consent"><input type="checkbox" name="consent" value="1" required><span>I agree to ${esc(C.name)} keeping my application to consider me for this and similar roles, as the <a class="link" href="/privacy/">privacy policy</a> describes.</span></label>
<label class="hp" aria-hidden="true">Leave this empty<input name="website_url" tabindex="-1" autocomplete="off"></label>
<div class="full form-foot"><button class="btn" type="submit">${job ? "Send application" : "Send my CV"}</button><p class="status" role="status" aria-live="polite"></p></div>
</form>`;
const careersHead = phead({ h: "Careers", lead: "Work on marketing, software and AI in one team, with tools that take the dull part off your hands.", trail: [["Careers"]], pic: "clapper" });
if (JOBS) {
  const list = JOBS.length
    ? `<div class="jobs">${JOBS.map((j) => `<a class="job" href="/careers/${j.slug}/"><b>${esc(j.title)}</b><span>${esc([j.department, ...jobFacts(j)].filter(Boolean).join(", "))}</span></a>`).join("")}</div>`
    : `<p class="lead">There are no open roles right now. If you are good at what you do, send us your CV anyway. We read every one.</p>`;
  add("/careers/", layout({ path: "/careers/", title: "Careers", fullTitle: `Careers: ${JOBS.length ? `${JOBS.length} open role${JOBS.length > 1 ? "s" : ""}` : "work with us"} | ${C.name}`, og: "careers",
    desc: JOBS.length ? `Open roles at ${C.name}: ${JOBS.slice(0, 3).map((j) => j.title).join(", ")}${JOBS.length > 3 ? " and more" : ""}. Apply online with your CV.` : `Work at ${C.name}: marketing, content, engineering and AI automation. Send us your CV.`,
    crumbs: [["Home", "/"], ["Careers", "/careers/"]], ld: [crumbsLd([["Home", "/"], ["Careers", "/careers/"]])],
    body: `${careersHead}
<section class="sec tight"><div class="wrap">${H2(JOBS.length ? "Open roles" : "Open roles", "h-mid")}<div style="margin-top:20px">${list}</div></div></section>
<section class="sec mist" id="apply"><div class="wrap two"><div class="stick">${H2(JOBS.length ? "Is your role missing?" : "Send us your CV")}<p class="lead gap">Tell us what you do best. When a role opens that fits, we get in touch.</p></div><div>${applyForm(null)}</div></div></section>` }));
  for (const j of JOBS) {
    const path = `/careers/${j.slug}/`, trail = [["Home", "/"], ["Careers", "/careers/"], [j.title, path]];
    const facts = [["Location", j.location || (j.work_mode === "remote" ? "Remote" : "")], ["Work", j.work_mode_label], ["Type", j.type_label], ["Experience", j.experience],
      ["Salary", salaryText(j.salary)], ["Openings", j.openings > 1 ? String(j.openings) : ""], ["Apply by", j.closes_on ? fmtDate(j.closes_on + "T00:00:00", true) : ""]].filter(([, v]) => v);
    add(path, layout({ path, title: j.title, fullTitle: [`${j.title}${j.location ? `, ${j.location}` : ""}: careers at ${C.name}`, `${j.title}: careers at ${C.name}`, `${j.title} | ${C.name}`].find((t) => t.length <= 66) || j.title, og: "careers", kind: "job",
      desc: j.summary || `${j.title} at ${C.name}.`, crumbs: trail, ld: [crumbsLd(trail), jobLd(j, abs(path))],
      body: `${phead({ h: j.title, lead: esc(j.summary), trail: [["Careers", "/careers/"], [j.title]], btns: `<a class="btn" href="#apply">Apply for this role</a>` })}
<section class="sec tight rule"><div class="wrap job-grid">
<article class="prose">${mdHtml(j.description || j.summary)}${j.skills?.length ? `<h2>Skills</h2><ul class="tags">${j.skills.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</article>
<aside aria-label="About the role"><dl class="sheet">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl><a class="btn" href="#apply">Apply now</a></aside>
</div></section>
<section class="sec mist" id="apply"><div class="wrap two"><div class="stick">${H2("Apply for this role")}<p class="lead gap">It takes two minutes. We read every application and reply to the people we would like to meet.</p></div><div>${applyForm(j)}</div></div></section>` }));
  }
} else {
  add("/careers/", layout({ path: "/careers/", title: "Careers", fullTitle: `Careers: marketing, content and engineering roles | ${C.name}`, og: "careers", desc: "Work at dotindot: roles in performance marketing, content, engineering and AI automation.",
    crumbs: [["Home", "/"], ["Careers", "/careers/"]], ld: [crumbsLd([["Home", "/"], ["Careers", "/careers/"]])],
    body: `${careersHead}
<section class="sec tight"><div class="wrap">${H2("Open roles", "h-mid")}<div class="jobs" style="margin-top:20px">${careers.map((r) => `<a class="job" href="mailto:${C.email}?subject=${encodeURIComponent("Application: " + r.title)}"><b>${esc(r.title)}</b><span>${esc(r.place)}. ${esc(r.text)}</span></a>`).join("")}</div>
<p class="lead" style="margin-top:32px">Is your role missing? Write to <a class="link" href="mailto:${C.email}?subject=${encodeURIComponent("Open application")}">${C.email}</a> with what you do best and a link to your work.</p></div></section>` }));
}
add("/careers/applied/", layout({ path: "/careers/applied/", title: "Application received", desc: "We've received your application.", noindex: true,
  body: phead({ h: "Your application has arrived", lead: "Thank you. We read every application and reply to the people we would like to meet.", cls: "center", btns: '<a class="btn" href="/careers/">Back to careers</a><a class="btn ghost" href="/about/">About us</a>' }) }));

// thanks, legal, 404
add("/thanks/", layout({ path: "/thanks/", title: "Thank you", desc: "We've received your message.", noindex: true,
  body: `${phead({ h: "Thank you. Your message has arrived.", lead: "This is what happens next." })}
<section class="sec tight" style="padding-top:0"><div class="wrap"><dl class="rows">${[["First", "A specialist reads your message."], ["Within one working day", "We reply by phone, email or WhatsApp with a few questions or a time for a call."], ["Before the call", "We look at your website, your visibility and your social media, so that the call is useful from the first minute."]].map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl>
<div class="btns" style="margin-top:36px"><a class="btn" href="/solutions/">See the solutions</a><a class="btn ghost" href="/">Back to the home page</a></div></div></section>` }));
const LEGAL_VARS = { name: C.name, email: C.email, domain: C.domain.replace(/^https?:\/\//, "") };
const legal = (key, h, desc, fullTitle) => add(`/${key}/`, layout({ path: `/${key}/`, title: h, fullTitle, desc,
  body: `<section class="phead plain"><div class="wrap">${H1(h)}<p class="meta">Last updated ${fmtDate(PG[`${key}_updated`] || "2026-11-09", true)}</p></div></section><section class="sec tight rule">${reading(mdHtml(PG[key] || PAGES0[key], LEGAL_VARS))}</section>` }));
legal("privacy", "Privacy policy", "What dotindot collects through this website and the chat assistant, why, and how to ask us to change or delete it.", `Privacy policy | ${C.name}`);
legal("terms", "Terms of use", "Terms of use for the dotindot website: what the content is for, what we promise and who owns what.", `Terms of use | ${C.name}`);
add("/404.html", layout({ path: "/404.html", title: "Page not found", desc: "That page doesn't exist.", noindex: true,
  body: phead({ h: "This page doesn't exist", lead: "It may have moved. These pages are a good place to start.", cls: "center", btns: '<a class="btn" href="/">Home page</a><a class="btn ghost" href="/services/">What we do</a><a class="btn ghost" href="/solutions/">Solutions</a><a class="btn ghost" href="/contact/">Contact</a>' }) }));

// who took the photographs: added last, when it is known which of them the pages show
{
  const of = [...SHOWN].map((k) => PHOTOS[k]).sort((a, b) => a.by.localeCompare(b.by, "en") || a.alt.localeCompare(b.alt, "en"));
  add("/picture-credits/", layout({ path: "/picture-credits/", title: "Picture credits", desc: "Who took the photographs on this website.", noindex: true,
    body: `${phead({ h: "Picture credits", lead: "The photographs on this website are stock pictures under the Unsplash licence. They show everyday work in general, not our team, our rooms or our clients.", trail: [["Picture credits"]], cls: "plain" })}
<section class="sec tight"><div class="wrap"><h2 class="sr">Photographers</h2><dl class="rows pair">${of.map((p) => `<div><dt>${p.link ? `<a class="link" href="${p.link}" rel="noopener" target="_blank" style="display:inline-block;padding:6px 0">${esc(p.by)}</a>` : esc(p.by)}</dt><dd>${esc(p.alt)}</dd></div>`).join("")}</dl></div></section>` }));
}

// ---------- write ----------
rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, "assets/fonts"), { recursive: true });
for (const f of ["favicon.svg", "app-icon.svg", "icon-192.png", "icon-512.png", "og.png", "wordmark-color.svg", "wordmark-white.svg", "mark-color.svg"]) cpSync(join(ROOT, "assets", f), join(OUT, "assets", f));
for (const f of ["favicon.ico", "apple-touch-icon.png"]) cpSync(join(ROOT, "assets", f), join(OUT, f)); // browsers and iOS ask for these at the root
for (const d of ["fonts", "og", "team"]) if (existsSync(join(ROOT, "assets", d))) cpSync(join(ROOT, "assets", d), join(OUT, "assets", d), { recursive: true });
mkdirSync(join(OUT, "assets/photos"), { recursive: true });
for (const [f, named] of Object.entries(photoFiles)) if (SHOWN.has(f.replace(/-[sw]-\d+\.webp$/, "")) || (!PREVIEW && f.endsWith("-s-480.webp"))) cpSync(join(ROOT, "assets/photos", f), join(OUT, "assets/photos", named)); // the smallest ones also for the editor
if (existsSync(MEDIA)) cpSync(MEDIA, join(OUT, "media"), { recursive: true }); // editor uploads (the app also serves them live at /media/)
writeFileSync(join(OUT, SITE_JS), JS);

function relativise(html, p) {
  const depth = p.split("/").length - 2;
  const pre = depth > 0 ? "../".repeat(depth) : "./";
  return html.replace(/(href|src)="\/((?!\/)[^"#?]*)([#?][^"]*)?"/g, (m, attr, path, tail) => {
    if (/^(assets|media)\//.test(path) || /\.[a-z0-9]{2,12}$/i.test(path)) return `${attr}="${pre}${path}${tail || ""}"`;
    return `${attr}="${pre}${path}${path && !path.endsWith("/") ? "/" : ""}index.html${tail || ""}"`;
  }).replace(/ srcset="([^"]*)"/g, (m, list) => ` srcset="${list.replace(/(^|, )\//g, `$1${pre}`)}"`).replace(/\{\{R\}\}/g, pre).replace(/data-next="\/([^"]*)"/g, (m, path) => `data-next="${pre}${path}index.html"`);
}
for (const [p, h] of pages) {
  const html = PREVIEW ? relativise(h, p) : h.replace(/\{\{R\}\}/g, "/");
  const to = p.endsWith(".html") ? join(OUT, p) : join(OUT, p, "index.html");
  mkdirSync(dirname(to), { recursive: true });
  writeFileSync(to, html);
}

const live = pages.map(([p]) => p).filter((p) => !p.endsWith(".html") && p !== "/thanks/" && p !== "/careers/applied/" && p !== "/picture-credits/");
writeFileSync(join(OUT, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${live.map((p) => `<url><loc>${abs(p)}</loc><lastmod>${today}</lastmod><changefreq>${p === "/" ? "weekly" : "monthly"}</changefreq><priority>${p === "/" ? "1.0" : p.split("/").length <= 3 ? "0.8" : "0.6"}</priority></url>`).join("\n")}\n</urlset>\n`);
{
  const rules = "Allow: /\nDisallow: /app/\nDisallow: /api/\nDisallow: /thanks/\n";
  const ai = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot", "Google-Extended", "Applebot-Extended"];
  writeFileSync(join(OUT, "robots.txt"), `User-agent: *\n${rules}\n# AI assistants are welcome. Start at /llms.txt\n${ai.map((b) => `User-agent: ${b}\n`).join("")}${rules}\nSitemap: ${abs("/sitemap.xml")}\n`);
}
const LLMS = `# ${C.name}

> ${C.name} (dotindot) is an ${WHAT} based in India, working since 2020. It covers one line, from the first click to the final invoice: ${stages.map((s) => s.name.toLowerCase().replace(/\bai\b/g, "AI").replace(/\berp\b/g, "ERP")).join(", ")}. Quotes and invoices in ${curList}. Contact: ${C.email}.${locations.length ? ` Offices: ${locations.map((l) => [l.name, l.city].filter((v, i, a) => v && a.indexOf(v) === i).join(", ")).join("; ")}.` : ""}

How it works: a free audit, a fixed quotation (never a percentage of the advertising budget), monthly services with 30 days' notice, projects with a fixed scope, a client login with current figures, and a monthly review. AI prepares, people decide.

## AI first
- [What AI-first means](${abs("/ai-first/")}): what AI does and what people do in each service, what is never left to AI, and how data is protected
- [${svcBy["ai-chatbots"].name}](${abs("/services/ai-chatbots/")}): ${aiKinds.map(([k]) => k.replace(/^Your /, "").replace(/^./, (c) => (/WhatsApp|Instagram/.test(k) ? c : c.toLowerCase()))).join(", ")}
- [${svcBy["ai-automation"].name}](${abs("/services/ai-automation/")}): ${aiTeams.map(([k]) => k.toLowerCase()).join(", ")}

## Services
${services.map((s) => `- [${s.name}](${abs(`/services/${s.slug}/`)}): ${s.short}`).join("\n")}

## Solutions
${solutions.map((x) => `- ${x.page ? `[${x.title}](${abs(solUrl(x))})` : x.title}${x.lead || x.industry ? `: ${x.lead || x.industry}` : ""}`).join("\n")}

## Company
- [Why dotindot](${abs("/why-dotindot/")}): six reasons, each with something to check
- [How we work](${abs("/process/")}): audit, plan, build, grow, and the terms in short
- [About us](${abs("/about/")}): company profile
- [Free audit](${abs("/free-audit/")}): what is included and how to request one
- [Contact](${abs("/contact/")})
- [Careers](${abs("/careers/")})

## Markets
${markets.map((m) => `- [${m.country}](${abs(`/markets/${m.slug}/`)}): invoiced in ${m.cur}`).join("\n")}

## Free tools
- [Website speed test](${abs("/speed-test/")}): Google PageSpeed score in about 30 seconds
- [Marketing health check](${abs("/growth-score/")}): six questions, a score out of 100

## Insights
${insights.map((a) => `- [${a.title}](${abs(`/insights/${a.slug}/`)}): ${a.summary}`).join("\n")}
${JOBS && JOBS.length ? `\n## Careers\n${JOBS.map((j) => `- [${j.title}](${abs(`/careers/${j.slug}/`)}): ${jobFacts(j).join(", ")}`).join("\n")}\n` : ""}
## Optional
- [Full text of the site](${abs("/llms-full.txt")})
`;
writeFileSync(join(OUT, "llms.txt"), (PG.llms || "").trim() ? PG.llms.trim() + "\n" : LLMS);
// a page as plain text, for the AI assistants that read llms-full.txt: no menus and no buttons, one line for each point, tables with bars
const strip = (h) => [
  [/<figure class="(?:scr|rec|rec talk)" role="img" aria-label="([^"]*)"[\s\S]*?<\/figure>/g, "\n($1)\n"],
  [/<div class="solx-view"[\s\S]*?<\/div><\/div><\/div>|<span class="ph[^>]*>[\s\S]*?<\/span>/g, ""],
  [/<(script|style|svg|form|nav|label)\b[\s\S]*?<\/\1>|<div class="btns"[\s\S]*?<\/div>|<(div|span)[^>]*aria-hidden="true"[^>]*>[\s\S]*?<\/\2>/g, ""],
  [/<b class="by[^>]*>([^<]*)<\/b>|<span class="when">([^<]*)<\/span>|(?<=<li[^>]*>)<b>([^<]*)<\/b>/g, "$1$2$3: "], [/<\/p><span class="by[^>]*>([^<]*)<\/span>/g, " ($1)</p>"], [/<\/b>(?=\s*<(?:span|p)\b)/g, ": "], [/<small[^>]*>([\s\S]*?)<\/small>/g, " ($1) "],
  [/<img[^>]*?\balt="([^"]+)"[^>]*>/g, " $1 "], [/<h([1-3])[^>]*>/g, (m, n) => `\n${"#".repeat(+n)} `], [/<li[^>]*>|<dt>/g, "\n- "], [/<\/dt>/g, ": "],
  [/<\/t[hd]>(?=\s*<t[hd])/g, " | "], [/<\/(p|h[1-4]|summary|dd|figcaption|legend|tr|li|ul|ol|dl|div)>|<br\s*\/?>/g, "\n"], [/<\/(b|span|a)>/g, " "], [/<[^>]+>/g, ""],
  [/&lt;/g, "<"], [/&gt;/g, ">"], [/&quot;/g, '"'], [/&amp;/g, "&"], [/[ \t]+/g, " "], [/ ([.,:;])/g, "$1"], [/ *\n */g, "\n"], [/\n-\n+(?=#)/g, "\n"], [/\n-\n+(?=[^-\s])/g, "\n- "], [/\n-(?=\n)/g, ""], [/\n{3,}/g, "\n\n"], [/(?<=\n- [^\n]*)\n\n(?=- )/g, "\n"], [/, now --:-- ?/g, "\n"], [/^--:--:? ?|(?<=^- [^\n]*):(?=$)/gm, ""],
].reduce((t, [a, b]) => t.replace(a, b), h.slice(h.indexOf("<main"), h.indexOf("</main>"))).trim();
writeFileSync(join(OUT, "llms-full.txt"), `# ${C.name}: full text of the website\n` + pages.filter(([p]) => live.includes(p)).map(([p, h]) => `\n\n---\nURL: ${abs(p)}\n\n${strip(h)}`).join(""));
writeFileSync(join(OUT, "humans.txt"), `/* TEAM */\nCompany: ${C.name}${team.length ? "\n" + team.map((p) => `${p.role}: ${p.name}`).join("\n") : ""}\nContact: ${C.email}\nFrom: India, working worldwide\n\n/* SITE */\nLast update: ${today}\nStandards: HTML, CSS, a little JavaScript\nFonts: Archivo\n`);
mkdirSync(join(OUT, ".well-known"), { recursive: true });
writeFileSync(join(OUT, ".well-known/security.txt"), `Contact: mailto:${C.email}\nExpires: ${new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10)}T00:00:00.000Z\nPreferred-Languages: en\nCanonical: ${abs("/.well-known/security.txt")}\n`);
// for the app: the page list (Website → SEO), the generated llms.txt (Website → Pages), where each photograph is shown (Website → Photos)
// and what the chat assistant may say
if (!PREVIEW) writeFileSync(join(ROOT, "site-index.json"), JSON.stringify({
  built_at: new Date().toISOString(), pages: INDEX, llms_generated: LLMS,
  photos: Object.entries(PHOTOS).map(([key, x]) => { const own = ownPhoto(key), mark = own ? own.image : `/assets/photos/${key}-`; return { key, shows: x.alt, by: x.by, link: x.link, thumb: photoUrl(key, "s", 480), spot: pages[0][1].indexOf(mark), pages: pages.filter(([, h]) => h.includes(mark)).map(([to]) => to) }; }),
  knowledge: {
    name: C.name, domain: C.domain, tagline: "From the first click to the final invoice.",
    about: `an ${WHAT} based in India, working since 2020. One team covers marketing and content, websites and e-commerce, AI chatbots and automation, and ERP and business software, from the first click to the final invoice.`,
    links: { audit: abs("/free-audit/"), contact: abs("/contact/"), solutions: abs("/solutions/"), why: abs("/why-dotindot/"), ai_first: abs("/ai-first/"), speed_test: abs("/speed-test/"), health_check: abs("/growth-score/"), insights: abs("/insights/") },
    contact: { email: C.email, phone: C.phoneDisplay || C.phone, whatsapp: C.whatsapp ? `https://wa.me/${C.whatsapp}` : "" },
    solutions: solutions.map((x) => ({ name: x.title, made_for: x.industry, in_one_sentence: x.lead || x.summary, parts: x.parts.map(([h]) => h).join(", "), works_with: x.connects, built_with: x.tech, ...(x.page ? { url: abs(solUrl(x)) } : {}) })),
    technology: technology.map((x) => x.join(": ")),
    why_us: why.map((r) => `${r.title}: ${r.text} ${r.proof}`), our_terms: Object.fromEntries(terms), how_we_work: steps.map((x) => `${x.title} (${x.when}): ${x.text} You receive: ${x.get}`), faqs,
    industries,
    services: services.map((x) => ({ name: x.name, part: (stages.find((s) => s.key === x.group) || {}).name, also_called: x.aka, in_simple_words: x.plain, you_get: x.gets, we_need_from_you: x.needs, url: abs(`/services/${x.slug}/`) })),
    needs_to_service: needs.map(([q, slug]) => ({ customer_says: q, service: svcBy[slug]?.name })),
    offices: locations.map((l) => ({ name: l.name, address: [l.address.replace(/\n/g, ", "), l.city, l.country].filter(Boolean).join(", "), phone: l.phone || "", email: l.email || "", hours: l.hours || "" })),
    markets: markets.map((m) => ({ country: m.country, city: m.city, currency: m.cur, url: abs(`/markets/${m.slug}/`) })), currencies: CURS,
    careers: { url: abs("/careers/"), open_roles: (JOBS || []).map((j) => ({ title: j.title, team: j.department, where: jobFacts(j).join(", "), url: abs(`/careers/${j.slug}/`) })) },
    ai_first: { chatbots_answer_on: aiKinds.map(([k, , g]) => `${k}: ${g}`), runs_by_itself: aiRuns.map(([when, what]) => `${when}: ${what}`), never_left_to_ai: aiNever,
      questions: [...aiFaqs, ...svcBy["ai-chatbots"].faq, ...svcBy["ai-automation"].faq].filter(([q], i, all) => all.findIndex(([x]) => x === q) === i) },
    words_explained: Object.fromEntries(glossary),
    insights: insights.map((x) => ({ title: x.title, url: abs(`/insights/${x.slug}/`) })),      // last, because the assistant reads the first 38,000 characters
  },
}, null, 1));
writeFileSync(join(OUT, "manifest.webmanifest"), JSON.stringify({ name: C.name, short_name: C.shortName, start_url: "/", display: "browser", background_color: "#ffffff", theme_color: "#ffffff", icons: [{ src: "/assets/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any maskable" }, { src: "/assets/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any maskable" }, { src: "/assets/favicon.svg", sizes: "any", type: "image/svg+xml" }] }));
writeFileSync(join(OUT, ".htaccess"), `# dotindot.in — Apache (Hostinger)
Options -Indexes
ErrorDocument 404 /404.html
RewriteEngine On
RewriteCond %{HTTPS} off
RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]
RewriteCond %{HTTP_HOST} ^www\\.(.+)$ [NC]
RewriteRule ^ https://%1%{REQUEST_URI} [L,R=301]
RewriteCond %{REQUEST_FILENAME} -d
RewriteRule ^(.*[^/])$ /$1/ [L,R=301]
# old pages from the previous site
RewriteRule ^locations(/.*)?$ /about/ [L,R=301]
RewriteRule ^(work|clients|our-work)(/.*)?$ /solutions/ [L,R=301]
RewriteRule ^thank-you/?$ /thanks/ [L,R=301]
RewriteRule ^services/brand-video/?$ /services/branding-design/ [L,R=301]
<IfModule mod_headers.c>
  Header set X-Content-Type-Options "nosniff"
  Header set Referrer-Policy "strict-origin-when-cross-origin"
  Header set Permissions-Policy "camera=(), microphone=(), geolocation=()"
  Header set Strict-Transport-Security "max-age=31536000; includeSubDomains"
  <FilesMatch "\\.(svg|png|jpg|jpeg|webp|avif|ico)$">Header set Cache-Control "public, max-age=86400"</FilesMatch>
  <FilesMatch "(\\.[0-9a-f]{8}\\.(js|json)|\\.woff2)$">Header set Cache-Control "public, max-age=31536000, immutable"</FilesMatch>
  <FilesMatch "\\.(html|xml|txt|webmanifest)$">Header set Cache-Control "public, max-age=600, must-revalidate"</FilesMatch>
</IfModule>
<IfModule mod_deflate.c>
  AddOutputFilterByType DEFLATE text/html text/plain text/xml text/css application/javascript application/json image/svg+xml application/manifest+json
</IfModule>
<IfModule mod_mime.c>
  AddType image/svg+xml .svg
  AddType application/manifest+json .webmanifest
  AddType font/woff2 .woff2
  AddCharset UTF-8 .html .txt .xml .js .css
</IfModule>
`);
console.log(`built ${pages.length} pages → ${OUT}${PREVIEW ? " (preview)" : ""}`);
