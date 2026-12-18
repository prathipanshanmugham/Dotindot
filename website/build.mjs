// dotindot.in static site builder — `node build.mjs` → dist/. No framework. PREVIEW=1 builds relative links for a preview host.
import { readFileSync, writeFileSync, mkdirSync, rmSync, cpSync, statSync, existsSync } from "node:fs";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { services, practices, needs, glossary, steps, aiHuman, values, faqs, whyUs, expertise, industries, insights as INSIGHTS0, careers, tools, markets, quiz, seoTitles, automations } from "./src/content.mjs";

const ROOT = dirname(fileURLToPath(import.meta.url));
const C = JSON.parse(readFileSync(join(ROOT, "site.config.json"), "utf8"));
if (process.env.INTAKE_URL) C.leadIntakeUrl = process.env.INTAKE_URL; // for local end-to-end tests
// What the website editor (employee app → Website) publishes overrides site.config.json: clients, testimonials,
// team, case studies, key numbers and contact details. The backend writes this file, then rebuilds.
const CONTENT_FILE = process.env.CONTENT_FILE || join(ROOT, "content.json");
let X = {};
if (existsSync(CONTENT_FILE)) {
  try {
    X = JSON.parse(readFileSync(CONTENT_FILE, "utf8"));
    for (const k of ["clients", "testimonials", "team", "caseStudies", "proof"]) if (Array.isArray(X[k])) C[k] = X[k];
    for (const k of ["email", "phone", "phoneDisplay", "whatsapp"]) if (typeof X[k] === "string") C[k] = X[k];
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
const CURS = [...new Set(["USD", ...markets.map((m) => m.cur)])];
const curList = CURS.slice(0, -1).join(", ") + " or " + CURS[CURS.length - 1];
const MEDIA = process.env.WEBSITE_MEDIA_DIR || join(ROOT, "media");
const OUT = process.env.OUT_DIR ? resolve(process.env.OUT_DIR) : join(ROOT, "dist"); // deploy builds into a temp folder, then swaps
const PREVIEW = !!process.env.PREVIEW;
// links into the app (/app/...). A preview build points at the app preview copied to app/ (hash routes).
const appHref = (u) => (PREVIEW && u.startsWith("/app/") ? (process.env.APP_ORIGIN ? process.env.APP_ORIGIN + u : `{{R}}app/index.html#${u.slice(4)}`) : u);
const CSS = readFileSync(join(ROOT, "src/styles.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/\n\s*/g, "").replace(/\s*([{};,>])\s*/g, "$1").replace(/;}/g, "}");
let JS = readFileSync(join(ROOT, "src/site.js"), "utf8");
try { const { execFileSync } = await import("node:child_process"); JS = execFileSync("esbuild", ["--minify", "--target=es2017", "--loader=js"], { input: JS, encoding: "utf8", stdio: ["pipe", "pipe", "ignore"] }); } catch (e) { /* esbuild not installed: ship it unminified */ }
const hash = (s) => createHash("sha1").update(s).digest("hex").slice(0, 8);
const SITE_JS = `assets/site.${hash(JS)}.js`;
const LENIS = readFileSync(join(ROOT, "assets/vendor/lenis.min.js"), "utf8");
const LENIS_JS = `assets/lenis.${hash(LENIS)}.js`;
const MAP = readFileSync(join(ROOT, "assets/vendor/worldmap.json"), "utf8");
const MAP_JSON = `assets/worldmap.${hash(MAP)}.json`;

const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const md = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");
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
    if (h) { flushP(); flushL(); out.push(`<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`); continue; }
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
const PROPER = /^(Google|Facebook|Instagram|YouTube|WhatsApp|LinkedIn|ChatGPT|Gemini|TikTok)$/;
const lc = (s) => s.split(" ").map((w) => (/^[A-Z]{2,}$/.test(w) || PROPER.test(w) ? w : w.toLowerCase())).join(" ");
const abs = (p) => C.domain.replace(/\/$/, "") + p;
const tel = (C.phone || "").replace(/[^\d+]/g, "");
const wa = (t) => `https://wa.me/${C.whatsapp}?text=${encodeURIComponent(t || "Hello Dotindot, I'd like to talk about growing our business.")}`;
const today = new Date().toISOString().slice(0, 10);
const year = new Date().getFullYear();
const initials = (n) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
const clients = (C.clients || []).filter((c) => c && c.name);
const testimonials = (C.testimonials || []).filter((t) => t && t.quote && t.name);
const cases = (C.caseStudies || []).filter((c) => c && c.title);
const team = (C.team || []).filter((p) => p && p.name);
const PROOF_LABELS = { clientsServed: "Clients served", countries: "Countries", adSpendManaged: "Ad spend managed", leadsGenerated: "Leads generated" };
const proof = (Array.isArray(C.proof) ? C.proof : Object.entries(C.proof || {}).filter(([k, v]) => !k.startsWith("_") && v).map(([k, v]) => ({ value: v, label: PROOF_LABELS[k] || k })))
  .filter((p) => p && p.value && p.label);

const I = {
  arrow: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  chev: '<svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
  menu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  user: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4.5 20.5c1.2-3.6 4-5.5 7.5-5.5s6.3 1.9 7.5 5.5"/></svg>',
  lock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4.5" y="10.5" width="15" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>',
};
const go = (t) => `<span class="go">${esc(t)} ${I.arrow}</span>`;
// headings end with the logo's orange full stop
const stop = '<span class="stop">.</span>';
const withStop = (t) => (/[.?!]$/.test(t) ? esc(t.replace(/\.$/, "")) + (t.endsWith(".") ? stop : "") : esc(t) + stop);
const H1 = (t, cls = "h-page") => `<h1 class="${cls}">${withStop(t)}</h1>`;
const H2 = (t, cls = "h-sec") => `<h2 class="${cls}">${withStop(t)}</h2>`;
const crumbs = (items) => `<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a>${items.map(([n, u]) => (u ? `<span><a href="${u}">${esc(n)}</a></span>` : `<span aria-current="page">${esc(n)}</span>`)).join("")}</nav>`;
const phero = ({ h, lead, trail = [], btns = "", cls = "", note = "" }) => `<section class="phero ${cls}"><div class="wrap">${trail.length ? crumbs(trail) : ""}${H1(h)}${lead ? `<p class="lead">${lead}</p>` : ""}${note ? `<p class="aka">${note}</p>` : ""}${btns ? `<div class="btns">${btns}</div>` : ""}</div></section>`;

// ---------- schema ----------
const postal = (l) => (l ? { "@type": "PostalAddress", streetAddress: l.address.replace(/\s*\n\s*/g, ", "), ...(l.city ? { addressLocality: l.city } : {}), addressCountry: l.country || "IN" } : { "@type": "PostalAddress", addressCountry: "IN" });
const ORG = {
  "@context": "https://schema.org", "@type": "Organization", "@id": abs("/#org"), name: C.name, alternateName: C.shortName, url: abs("/"), logo: abs("/assets/icon-512.png"), image: abs("/assets/og.png"),
  description: "AI-first marketing and technology agency for brands worldwide: performance marketing, social media management, SEO and AI search, influencer marketing, e-commerce management, website design and development, ERP and custom software, AI automation and chatbots, branding and design, and video production.",
  email: C.email, telephone: C.phone, areaServed: "Worldwide", address: postal(locations.find((l) => l.hq) || locations[0]),
  ...(locations.length ? { location: locations.map((l) => ({ "@type": "Place", name: `${C.name}, ${l.name}`, address: postal(l), ...(l.phone ? { telephone: l.phone } : {}) })) } : {}),
  sameAs: SOCIALS.filter((s) => !["whatsapp", "telegram"].includes(s.platform)).map((s) => s.url), knowsAbout: services.map((s) => s.aka.replace(/^./, (c) => c.toUpperCase())).concat(["Generative engine optimisation", "Conversion rate optimisation"]),
  slogan: "Marketing that performs. Technology that scales.",
  ...(team.length ? { founder: team.filter((p) => /founder/i.test(p.role)).map((p) => ({ "@type": "Person", name: p.name, jobTitle: p.role })) } : {}),
  contactPoint: { "@type": "ContactPoint", contactType: "sales", email: C.email, telephone: C.phone, areaServed: "Worldwide", availableLanguage: ["English"] },
};
const SITE = { "@context": "https://schema.org", "@type": "WebSite", "@id": abs("/#site"), url: abs("/"), name: C.name, publisher: { "@id": abs("/#org") }, inLanguage: "en" };
const crumbsLd = (items) => ({ "@context": "https://schema.org", "@type": "BreadcrumbList", itemListElement: items.map(([name, url], i) => ({ "@type": "ListItem", position: i + 1, name, item: abs(url) })) });
const faqLd = (qa) => ({ "@context": "https://schema.org", "@type": "FAQPage", mainEntity: qa.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) });
const reviewLd = () => (testimonials.length ? [{ "@context": "https://schema.org", "@type": "ItemList", name: "Client testimonials", itemListElement: testimonials.map((t, i) => ({ "@type": "ListItem", position: i + 1, item: { "@type": "Review", reviewBody: t.quote, author: { "@type": "Person", name: t.name }, itemReviewed: { "@id": abs("/#org") } } })) }] : []);

// ---------- layout ----------
const NAV = [["/", "Home"], ["/services/", "Services"], ["/about/", "About"], ["/insights/", "Insights"], ["/contact/", "Contact"]];
const current = (path, p) => (p === "/" ? path === "/" : path.startsWith(p));
function header(path) {
  const items = NAV.map(([p, l]) => {
    const cur = current(path, p) ? ' aria-current="page"' : "";
    if (p !== "/services/") return `<li><a class="nav-link" href="${p}"${cur}>${l}</a></li>`;
    return `<li class="has-mega"><a class="nav-link" href="/services/"${cur} aria-haspopup="true" aria-expanded="false" aria-controls="mega">Services ${I.chev}</a>
<div class="mega" id="mega"><div class="mega-in"><div class="mega-intro"><h2>Services</h2><p>Ten services across marketing, technology and e-commerce, and creative, delivered by one team.</p><a class="go" href="/services/">All services ${I.arrow}</a></div>
<div class="mega-grid">${practices.map(([k, label]) => `<div class="mega-col"><p class="mega-h">${esc(label)}</p>${services.filter((s) => s.group === k).map((s) => `<a href="/services/${s.slug}/"><b>${esc(s.name)}</b></a>`).join("")}</div>`).join("")}</div></div></div></li>`;
  }).join("");
  return `<header class="hdr" data-hdr><div class="wrap hdr-in">
<a class="logo" href="/" aria-label="${esc(C.name)} home"><img src="/assets/wordmark-color.svg" alt="dotindot." width="128" height="25"></a>
<nav class="nav" aria-label="Main"><ul>${items}</ul></nav>
<div class="hdr-act"><button class="ask-dot" type="button" data-chat>${dotMark}<span>Ask Dot</span></button><a class="btn sm" href="/free-audit/">Get a free audit</a></div>
<button class="burger" type="button" aria-label="Open menu" aria-expanded="false" aria-controls="mnav">${I.menu}</button>
</div></header>
<div class="mnav" id="mnav" aria-hidden="true">
<div class="mnav-top"><a class="logo" href="/" aria-label="${esc(C.name)} home"><img src="/assets/wordmark-color.svg" alt="dotindot." width="128" height="25"></a><button class="mnav-close" type="button" aria-label="Close menu">×</button></div>
<nav aria-label="Menu">${NAV.map(([p, l]) => (p === "/services/" ? `<details><summary>Services ${I.chev}</summary><div><a href="/services/">All services</a>${practices.map(([k, label]) => `<p class="mnav-h">${esc(label)}</p>${services.filter((s) => s.group === k).map((s) => `<a href="/services/${s.slug}/">${esc(s.name)}</a>`).join("")}`).join("")}</div></details>` : `<a href="${p}"${current(path, p) ? ' aria-current="page"' : ""}>${l}</a>`)).join("")}</nav>
<div class="mnav-foot"><a class="btn" href="/free-audit/">Get a free growth audit</a><p><a href="mailto:${C.email}">${C.email}</a><a href="${wa()}" target="_blank" rel="noopener">WhatsApp</a><a href="#" data-chat>Ask Dot</a></p></div>
</div>`;
}

function footer() {
  const socIcons = SOCIALS.map((s) => `<li><a href="${esc(s.url)}" rel="me" aria-label="${esc(C.name)} on ${esc(s.name)}" title="${esc(s.name)}">${SOCIAL_ICON[s.platform] || SOCIAL_ICON.other}</a></li>`).join("");
  return newTab(`<footer class="ftr"><div class="wrap">
<div class="ftr-grid">
<div class="ftr-brand"><img src="/assets/wordmark-color.svg" alt="dotindot." width="150" height="29"><p>${esc(C.name)} is an AI-first growth agency for brands worldwide: marketing that performs and technology that scales.</p>
<div class="contact"><a href="mailto:${C.email}">${C.email}</a><a href="tel:${tel}">${esc(C.phoneDisplay)}</a><a href="${wa()}" target="_blank" rel="noopener">WhatsApp</a></div>
${locations.length ? `<p class="ftr-offices"><a href="/contact/#offices">Offices</a>: ${locations.map((l) => esc(l.name)).join(", ")}</p>` : ""}
${socIcons ? `<ul class="social" aria-label="Follow us">${socIcons}</ul>` : ""}</div>
<div><h3>Services</h3><ul>${services.map((s) => `<li><a href="/services/${s.slug}/">${esc(s.name)}</a></li>`).join("")}</ul></div>
<div><h3>Company</h3><ul><li><a href="/about/">About</a></li><li><a href="/clients/">Clients</a></li><li><a href="/process/">How we work</a></li><li><a href="/insights/">Insights</a></li><li><a href="/careers/">Careers</a></li><li><a href="/contact/">Contact</a></li></ul></div>
<div><h3>Resources</h3><ul><li><a href="/free-audit/">Free growth audit</a></li><li><a href="/speed-test/">Website speed test</a></li><li><a href="/growth-score/">Marketing health check</a></li><li><a href="/markets/">Markets</a></li></ul></div>
<div><h3>Markets</h3><ul>${markets.map((m) => `<li><a href="/markets/${m.slug}/">${esc(m.country)}</a></li>`).join("")}</ul></div>
</div>
<div class="ftr-bot">
<span>© ${year} ${esc(C.name)}</span>
<nav aria-label="Legal"><a href="/privacy/">Privacy</a><a href="/terms/">Terms</a><a href="/llms.txt">llms.txt</a></nav>
<span class="logins"><a href="${appHref(C.clientLogin)}" rel="nofollow">${I.user} Client login</a><a href="${appHref(C.employeeLogin)}" rel="nofollow">${I.lock} Employee login</a></span>
</div>
</div></footer>`);
}
// every link in the footer opens in a new tab (except email and phone links)
const newTab = (html) => html.replace(/<a (?![^>]*target=)([^>]*href="(?!mailto:|tel:)[^"]*"[^>]*)>/g, (m, attrs) =>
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
const CHAT_LINKS = Object.fromEntries([["/free-audit/", "Get a free growth audit"], ["/contact/", "Talk to a specialist"], ["/services/", "All services"], ["/process/", "How we work"],
  ["/speed-test/", "Test your website speed"], ["/growth-score/", "Take the marketing health check"], ["/insights/", "Read our insights"], ["/clients/", "Who we work with"], ["/markets/", "Markets we serve"], ["/about/", "About Dotindot"],
  ...services.map((x) => [`/services/${x.slug}/`, x.name]), ...markets.map((m) => [`/markets/${m.slug}/`, `Working with brands in ${m.name}`]),
  ...insights.map((a) => [`/insights/${a.slug}/`, a.title])].map(([p, t]) => [p, [t, href(p)]]));
const chatHint = (path) => {
  const sv = services.find((x) => path === `/services/${x.slug}/`), mk = markets.find((m) => path === `/markets/${m.slug}/`);
  if (sv) return `Questions about ${lc(sv.name)}? Ask me — I reply in seconds.`;
  if (mk) return `Growing in ${mk.name}? Ask me how we work with brands there.`;
  if (/^\/insights\/[^/]+\/$/.test(path)) return "Want this applied to your business? Ask me how.";
  if (path === "/speed-test/") return "Slow site? Ask me what we'd fix first.";
  if (path === "/growth-score/") return "Want help improving your score? Ask me.";
  return "Hi, I'm Dot! Want a few quick ideas to grow your brand? Ask me anything.";
};
function layout({ path, title, desc, body, ld = [], noindex = false, type = "website", fullTitle, og = "", ogImage = "", crumbs: trail = null, kind = "" }) {
  const url = abs(path);
  const t0 = fullTitle || `${title} — ${C.name}`, ov = (SEO.pages || {})[path] || {};
  if (!noindex) INDEX.push({ path, title: t0, description: desc, kind: kind || (type === "article" ? "article" : "page") });
  const t = ov.title || t0;
  desc = ov.description || desc;
  const ogImg = ogImage ? `/${ogImage.replace(/^\//, "")}` : og && existsSync(join(ROOT, `assets/og/${og}.jpg`)) ? `/assets/og/${og}.jpg` : "/assets/og.png";
  const page = { "@context": "https://schema.org", "@type": path.startsWith("/contact") ? "ContactPage" : path.startsWith("/about") ? "AboutPage" : "WebPage", "@id": url + "#webpage", url, name: t, description: desc, inLanguage: "en", isPartOf: { "@id": abs("/#site") }, about: { "@id": abs("/#org") }, primaryImageOfPage: abs(ogImg), speakable: { "@type": "SpeakableSpecification", cssSelector: ["h1", ".lead"] }, ...(trail ? { breadcrumb: crumbsLd(trail) } : {}) };
  const verify = [C.verify && C.verify.google ? `<meta name="google-site-verification" content="${esc(C.verify.google)}">` : "", C.verify && C.verify.bing ? `<meta name="msvalidate.01" content="${esc(C.verify.bing)}">` : ""].join("");
  const ga = C.ga4 ? `<script async src="https://www.googletagmanager.com/gtag/js?id=${C.ga4}"></script><script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config','${C.ga4}',{anonymize_ip:true})</script>` : "";
  const cfg = { intake: C.leadIntakeUrl, whatsapp: C.whatsapp, email: C.email, preview: PREVIEW, psiKey: C.pageSpeedApiKey || "",
    chat: CHAT.enabled ? { api: "/api/chat", name: CHAT.name || "Dot", greeting: CHAT.greeting || "", privacy: href("/privacy/"), hint: chatHint(path), links: CHAT_LINKS } : null };
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>${esc(t)}</title>
<meta name="description" content="${esc(desc)}">
<link rel="canonical" href="${url}">
<meta name="robots" content="${noindex ? "noindex,follow" : "index,follow,max-image-preview:large,max-snippet:-1"}">
<meta name="color-scheme" content="light only"><meta name="theme-color" content="#ffffff">
<link rel="icon" href="/favicon.ico?v=3" sizes="48x48"><link rel="icon" href="/assets/favicon.svg?v=3" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png?v=3"><link rel="manifest" href="/manifest.webmanifest">
<link rel="alternate" hreflang="en" href="${url}"><link rel="alternate" hreflang="x-default" href="${url}"><link rel="alternate" type="text/plain" title="LLM summary" href="/llms.txt">${verify}
<meta property="og:type" content="${type}"><meta property="og:site_name" content="${esc(C.name)}"><meta property="og:title" content="${esc(t)}"><meta property="og:description" content="${esc(desc)}"><meta property="og:url" content="${url}"><meta property="og:image" content="${abs(ogImg)}"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="${esc(C.name)}: ${esc(title || "Marketing that performs. Technology that scales.")}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="${esc(t)}"><meta name="twitter:description" content="${esc(desc)}"><meta name="twitter:image" content="${abs(ogImg)}"><meta property="og:locale" content="en_GB">
<link rel="preload" href="/assets/fonts/schibsted.woff2" as="font" type="font/woff2" crossorigin>
<script>document.documentElement.classList.add("js");setTimeout(function(){if(!window.__ddReady)document.documentElement.classList.remove("js")},4000)</script>
<script>addEventListener("pagereveal",function(e){if(!e.viewTransition)return;try{var p=JSON.parse(sessionStorage.getItem("dd_vt")||"null");sessionStorage.removeItem("dd_vt");if(p){var s=document.documentElement.style;s.setProperty("--vx",p[0]+"px");s.setProperty("--vy",p[1]+"px")}}catch(x){}})</script>
<style>${CSS}</style>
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
<script defer src="/${LENIS_JS}"></script>
<script defer src="/${SITE_JS}"></script>
</body></html>`;
}

// ---------- shared blocks ----------
const interestOpts = (pre) => practices.map(([k, label]) => `<optgroup label="${esc(label)}">${services.filter((s) => s.group === k)
  .map((s) => `<option${pre && pre === s.slug ? " selected" : ""}>${esc(s.name)}</option>`).join("")}</optgroup>`).join("") + "<option>Not sure yet</option>";
const budgetSel = `<select name="budget" data-budget><option value="">Prefer not to say</option><option>Under $1,500 a month</option><option>$1,500 – $5,000 a month</option><option>$5,000 – $15,000 a month</option><option>$15,000+ a month</option><option>A one-off project</option></select>`;
const leadForm = (id, { pre = "", next = "/thanks/", button = "Send enquiry", website = false } = {}) => `<form class="form" data-lead="${id}" data-next="${next}" novalidate>
<label>Name<input name="name" autocomplete="name" required></label>
<label>Company<input name="company" autocomplete="organization"></label>
<label>Work email<input name="email" type="email" inputmode="email" autocomplete="email"></label>
<label>Phone or WhatsApp<input name="phone" type="tel" inputmode="tel" autocomplete="tel"></label>
${website ? '<label class="full">Website or main social account<input name="website" inputmode="url" placeholder="https://"></label>' : ""}
<label>What do you need?<select name="interest">${interestOpts(pre)}</select></label>
<label><span>Monthly budget</span>${budgetSel}</label>
<label class="full"><span>Tell us about your goals <small>(optional)</small></span><textarea name="message" rows="4"></textarea></label>
<label class="hp" aria-hidden="true">Leave this empty<input name="website_url_hp" tabindex="-1" autocomplete="off"></label>
<div class="full form-foot"><button class="btn" type="submit">${esc(button)}</button><span class="fine">A specialist replies within one working day.</span><p class="status" role="status" aria-live="polite"></p></div>
</form>`;
const dotMark = '<svg class="dface" viewBox="0 0 140 179" aria-hidden="true"><path class="d-body" d="M0 0H50.5A89.5 89.5 0 0 1 50.5 179H0Z"/><g class="d-eye"><circle class="d-white" cx="52.5" cy="89.5" r="36"/><g class="d-look"><circle class="d-pupil" cx="52.5" cy="89.5" r="15.5"/><circle class="d-glint" cx="58.5" cy="83" r="4.6"/></g></g></svg>';
const talk = (id, { title = "Let's talk about your growth", text = "Tell us where you want your business to be in twelve months. A senior specialist replies within one working day, in your time zone.", pre = "", cls = "" } = {}) => `<section class="sec rule ${cls}" id="talk"><div class="wrap talk">
<div class="talk-aside">${H2(title)}<p class="lead">${esc(text)}</p>
<div class="direct"><a href="mailto:${C.email}">${C.email}<span>Email</span></a><a href="${wa()}" target="_blank" rel="noopener">WhatsApp<span>Chat now</span></a><a href="tel:${tel}">${esc(C.phoneDisplay)}<span>Call</span></a></div>
${CHAT.enabled ? `<p class="talk-dot"><button class="ask-dot" type="button" data-chat>${dotMark}<span>Or ask Dot, our assistant — answers in seconds</span></button></p>` : ""}</div>
<div data-reveal>${leadForm(id, { pre })}</div>
</div></section>`;
const faqBlock = (qa) => `<div class="faq">${qa.map(([q, a]) => `<details><summary>${esc(q)}<i aria-hidden="true"></i></summary><div class="ans"><p>${esc(a)}</p></div></details>`).join("")}</div>`;
const faqSec = (title, qa, cls = "") => `<section class="sec ${cls}"><div class="wrap two"><div>${H2(title)}</div><div data-reveal>${faqBlock(qa)}</div></div></section>`;
// every service, grouped by practice: name, one-line description and (detail) what it covers
const practiceList = (detail = false) => `<div class="practices">${practices.map(([k, label, about]) => `<div class="practice" data-reveal>
<div class="practice-h"><h3>${esc(label)}</h3><p>${esc(about)}</p></div>
<ul class="svc-rows" role="list">${services.filter((s) => s.group === k).map((s) => `<li><a class="svc-row" href="/services/${s.slug}/"><span class="svc-t"><b>${esc(s.name)}</b><span>${esc(s.short)}</span>${detail ? `<ul class="svc-inc">${s.highlights.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>` : ""}</span><span class="svc-go" aria-hidden="true">${I.arrow}</span></a></li>`).join("")}</ul>
</div>`).join("")}</div>`;
const logoWall = () => {
  if (!clients.length) return PREVIEW ? `<div class="ph"><b>Client logos</b>Add real clients in the app → Website → Clients. They appear here with their logo and a short description.</div>` : "";
  const rest = (4 - (clients.length % 4)) % 4 || 4;
  return `<ul class="logos" data-reveal>${clients.map((c) => `<li>${c.logo ? `<img src="/${esc(c.logo.replace(/^\//, ""))}" alt="${esc(c.name)}" loading="lazy">` : `<b>${esc(c.name)}</b>`}${c.industry ? `<span>${esc(c.industry)}</span>` : ""}${c.description ? `<p>${esc(c.description)}</p>` : ""}</li>`).join("")}
<li class="cta-cell" style="--span:${rest}"><b>Your brand</b><span><a class="link" href="/contact/">Start a project</a></span></li></ul>`;
};
const certStrip = () => (certs.length ? `<div class="certs" data-reveal><p class="label">Certifications and partnerships</p><ul>${certs.map((c) => {
  const inner = c.logo ? `<img src="/${esc(c.logo.replace(/^\//, ""))}" alt="${esc(c.name)}" loading="lazy">` : `<b>${esc(c.name)}</b>`;
  return `<li title="${esc(c.name)}">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${inner}</a>` : inner}</li>`;
}).join("")}</ul></div>` : "");
const mapsUrl = (l) => l.map_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent([C.name, l.address.replace(/\n/g, ", "), l.city, l.country].filter(Boolean).join(", "))}`;
const officesBlock = () => (locations.length ? `<section class="sec" id="offices"><div class="wrap"><div class="shead">${H2(locations.length > 1 ? "Our offices" : "Our office")}<p data-reveal>Visit us, call the office nearest you, or write to any of us: every office works with brands worldwide.</p></div>
<div class="offices" data-reveal-group>${locations.map((l) => `<article class="office" data-reveal><h3>${esc(l.name)}${l.hq ? '<span class="hq">Head office</span>' : ""}</h3>
<address>${esc(l.address).replace(/\n/g, "<br>")}${l.city || l.country ? `<br>${esc([l.city, l.country].filter(Boolean).join(", "))}` : ""}</address>
<p class="o-links">${l.phone ? `<a href="tel:${esc(l.phone.replace(/[^\d+]/g, ""))}">${esc(l.phone)}</a>` : ""}${l.email ? `<a href="mailto:${esc(l.email)}">${esc(l.email)}</a>` : ""}</p>
${l.hours ? `<p class="o-hours">${esc(l.hours)}</p>` : ""}<a class="go" href="${esc(mapsUrl(l))}" target="_blank" rel="noopener">Directions ${I.arrow}</a></article>`).join("")}</div></div></section>` : "");
const quoteBlock = () => {
  if (!testimonials.length) return PREVIEW ? `<div class="quotes"><div class="ph"><b>Client testimonials</b>Real quotes appear here once added in the app → Website → Testimonials, with the client's permission. Nothing is shown until then.</div></div>` : "";
  const many = testimonials.length > 1;
  return `<div class="quotes"${many ? ` data-n="${testimonials.length}"` : ""} aria-roledescription="carousel" aria-label="Client testimonials">${testimonials.map((t, i) => `<figure class="quote${i ? "" : " on"}"><blockquote>${esc(t.quote)}</blockquote><figcaption>${t.photo ? `<img class="mono" src="/${esc(t.photo.replace(/^\//, ""))}" alt="" loading="lazy" width="48" height="48">` : `<span class="mono" aria-hidden="true">${initials(t.name)}</span>`}<span><b>${esc(t.name)}</b><span>${esc([t.role, t.company].filter(Boolean).join(", "))}</span></span></figcaption></figure>`).join("")}
${many ? `<div class="q-nav"><button class="prev" type="button" aria-label="Previous testimonial">${I.arrow}</button><button class="next" type="button" aria-label="Next testimonial">${I.arrow}</button></div>` : ""}</div>`;
};
const caseList = () => (cases.length ? `<div class="cases" data-reveal>${cases.map((c) => `<article class="case"><div><b>${esc(c.client)}</b></div><div class="res">${esc(c.result || "")}</div><div><h3 class="h-mid">${esc(c.title)}</h3><p class="muted">${esc(c.summary || "")}</p></div></article>`).join("")}</div>` : "");
const teamGrid = () => (team.length ? `<div class="team" data-reveal>${team.map((p) => `<article class="person"><div class="pic">${p.photo ? `<img src="/${esc(p.photo.replace(/^\//, ""))}" alt="${esc(p.name)}" loading="lazy">` : `<span aria-hidden="true">${initials(p.name)}</span>`}</div><h3>${esc(p.name)}</h3><p>${esc(p.role)}</p>${p.bio ? `<p class="bio">${esc(p.bio)}</p>` : ""}${p.linkedin ? `<a class="link" href="${esc(p.linkedin)}" target="_blank" rel="noopener">LinkedIn</a>` : ""}</article>`).join("")}</div>` : "");
const whyGrid = () => `<div class="why" data-reveal>${whyUs.map(([h, p]) => `<div><h3>${esc(h)}</h3><p>${esc(p)}</p></div>`).join("")}</div>`;
const stepsBlock = () => `<div class="steps" data-steps><div class="steps-line" aria-hidden="true"><i></i></div>${steps.map((s) => `<article class="step" data-reveal><span class="n">${s.n}</span><h3>${esc(s.title)}</h3><span class="when">${esc(s.when)}</span><p>${esc(s.text)}</p></article>`).join("")}</div>`;
const fmtDate = (d, long) => new Date(d).toLocaleDateString("en-GB", { day: "numeric", month: long ? "long" : "short", year: "numeric" });
const postCards = (list, cls = "cols") => `<div class="posts ${cls}">${list.map((a) => `<article class="post" data-reveal><time datetime="${a.date}">${fmtDate(a.date)}</time><h3><a href="/insights/${a.slug}/">${esc(a.title)}</a></h3><p>${esc(a.summary)}</p>${cls === "rows" ? go(`${a.minutes} min read`) : ""}</article>`).join("")}</div>`;
const CLOCKS = markets.filter((m) => m.tz !== "Asia/Kolkata").map((m) => [m.city, m.tz]).concat([["India (HQ)", "Asia/Kolkata"]]);
const clocks = () => `<div class="clocks" data-reveal>${CLOCKS.map(([n, z]) => `<div class="clock" data-tz="${z}"><b>--:--</b><span><i></i>${esc(n)}</span></div>`).join("")}</div>`;
const quizBlock = (id) => `<div class="quiz" data-quiz="${id}">
<div class="qz-top"><div class="qz-bar" aria-hidden="true"><i style="width:0"></i></div><span class="qz-count">1 of ${quiz.length}</span></div>
<div class="qz-body"><p class="qz-q">${esc(quiz[0].q)}</p><div class="qz-opts">${quiz[0].a.map(([l]) => `<button type="button">${esc(l)}</button>`).join("")}</div></div>
<script type="application/json" class="qz-data">${JSON.stringify(quiz)}</script>
</div>`;
const speedBlock = () => `<div class="panel" data-speed>
<form class="inline-form sp-form" novalidate><label class="sr" for="sp-url">Website address</label><input id="sp-url" name="url" type="url" inputmode="url" autocomplete="url" placeholder="yourbrand.com" required><button class="btn" type="submit">Test my website</button></form>
<p class="fine" style="margin-top:12px">Takes 15–40 seconds. Powered by Google PageSpeed Insights. Nothing is stored unless you ask for the fix list.</p>
<div class="sp-out" aria-live="polite"></div>
</div>`;

// ---------- pages ----------
const pages = [];
const add = (p, html) => pages.push([p, html]);

// home: hero, then every service listed by practice
const servicesHome = () => `<section class="sec" id="services"><div class="wrap">
<div class="shead">${H2("Services")}<p data-reveal>Ten services across marketing, technology and e-commerce, and creative. Engage one service, or combine several under a single plan with one team and one monthly report.</p></div>
${practiceList(false)}
<p class="svc-more" data-reveal><a class="btn ghost" href="/services/">Compare all services</a><a class="link" href="/services/#pick">Not sure which service you need? See common objectives</a></p>
</div></section>`;
// AI automation: an example conversation that plays when it scrolls into view (site.js), static without scripts
const AI_CHAT = [["in", "Hi, do you install rooftop solar for factories?"],
  ["out", "Yes, we do. To size it properly, roughly what's your monthly electricity bill, and where is the site?"],
  ["in", "Around ₹3 lakh a month. The factory is in Coimbatore."],
  ["out", "Thanks! A bill that size usually makes a strong case for solar. Shall I book a free site survey? Our engineer is free Tuesday 11 am or Thursday 4 pm."],
  ["in", "Tuesday works."],
  ["out", "Booked: Tuesday, 11 am. You'll get a confirmation here with the engineer's name and number."]];
const aiDemo = () => `<figure class="ai-demo" data-demo>
<div class="phone" aria-label="Example conversation with an AI agent"><div class="ph-top"><span class="ph-av" aria-hidden="true">AI</span><div><b>A solar installer</b><small>AI assistant · online</small></div></div>
<div class="ph-chat">${AI_CHAT.map(([w, t]) => `<p class="b ${w}">${esc(t)}</p>`).join("")}
<p class="ph-crm"><b>New lead · Hot</b><span>Site survey booked for Tuesday, 11 am</span><span>Added to the CRM and sent to the sales team</span></p></div></div>
<figcaption>An example of an agent we'd build: it answers, qualifies, books the visit and updates your CRM, then a person takes over. <button class="ph-replay" type="button" hidden>Play again</button></figcaption></figure>`;
const aiSection = () => `<section class="sec" id="ai-automation"><div class="wrap ai-grid">
<div class="ai-copy">${H2("AI automation")}<p class="lead" data-reveal>We deploy AI assistants on the channels your customers already use, such as WhatsApp and your website, so every enquiry receives a response within seconds and routine work is automated.</p>
<ul class="ai-list">${automations.map(([h, t]) => `<li data-reveal><b>${esc(h)}</b><span>${esc(t)}</span></li>`).join("")}</ul>
<div class="btns" data-reveal><a class="btn" href="/services/ai-automation/">AI Automation & Chatbots</a>${CHAT.enabled ? '<button class="btn ghost" type="button" data-chat="What could AI automate in my business?">Try Dot, our assistant</button>' : ""}</div></div>
<div data-reveal>${aiDemo()}</div>
</div></section>`;
const homeFaq = faqs.slice(0, 6);
const heroLines = ["Marketing that performs", "Technology that scales"];
const homeBody = `
<section class="hero" aria-labelledby="h"><div class="wrap">
<h1 id="h" class="h-hero"><span class="sr">${heroLines.join(". ")}.</span><span aria-hidden="true">${heroLines.map((l, i) => `<span class="ln"><span style="--i:${i}">${esc(l).replace(/(\S+)$/, `<span class="nw">$1<span class="dot"></span></span>`)}</span></span>`).join("")}</span></h1>
<div class="hero-row"><div class="hero-copy">
<p class="lead">Dotindot Creative is an AI-first marketing and technology agency. We run performance marketing, social media, SEO and influencer campaigns; build websites, online stores and business software; automate customer communication with AI; and produce brand identity and video, for businesses in India and worldwide.</p>
<div class="btns"><a class="btn" href="/free-audit/">Get a free growth audit</a><a class="btn ghost" href="#services">View all services</a></div>
</div>
<div class="hero-map" data-map="/${MAP_JSON}" aria-hidden="true"><canvas></canvas></div></div>
<div class="facts">${proof.length >= 3 ? proof.slice(0, 3).map((p) => `<div><b>${esc(p.value)}</b><span>${esc(p.label)}</span></div>`).join("") : `<div><b>Ten services, one team</b><span>Marketing, technology, e-commerce and creative</span></div><div><b>Your hours, your currency</b><span>Quotes and invoices in ${CURS.length} currencies</span></div><div><b>A reply within one working day</b><span>From a specialist, not a ticket queue</span></div>`}</div>
</div></section>
${servicesHome()}

${aiSection()}

<section class="sec mist" id="clients"><div class="wrap">
<div class="shead">${H2("Who we work with")}<p data-reveal>${esc(PG.clients_intro || "Growth-focused businesses in energy, manufacturing, retail, e-commerce and professional services, from a first serious website to multi-market growth.")}</p></div>
${logoWall()}
<ul class="industries" data-reveal aria-label="Industries">${industries.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
${quoteBlock()}
${caseList()}
</div></section>

<section class="sec" id="why"><div class="wrap">
<div class="shead">${H2("Why brands choose Dotindot")}<p data-reveal>Experienced people, AI that speeds up the work, and reports you can actually read, without the cost of a traditional agency.</p></div>
${whyGrid()}
${certStrip()}
<div class="xp-grid">
<div data-reveal><h3 class="h-mid">Our expertise</h3><p class="muted" style="margin-top:12px;max-width:26em">One team covering every discipline your growth depends on, with the specialists working from the same plan.</p></div>
<div data-reveal><ul class="xp">${expertise.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
</div>
${team.length >= 2 ? `<div class="xp-grid"><div data-reveal><h3 class="h-mid">Leadership</h3></div><div>${teamGrid()}</div></div>` : ""}
<div class="xp-grid">
<div data-reveal><h3 class="h-mid">Platforms we work in</h3><p class="muted" style="margin-top:12px;max-width:26em">Certified tools and the platforms your customers already use. If your stack isn't listed, we have likely worked with it.</p></div>
<ul class="tools" data-reveal>${tools.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
</div>
</div></section>

<section class="sec mist"><div class="wrap">
<div class="shead">${H2("How we work")}<p data-reveal>A clear path from the first conversation to measurable growth, with fixed quotations and month-to-month terms.</p></div>
${stepsBlock()}
</div></section>

<section class="sec"><div class="wrap">
<div class="shead">${H2("Insights")}<p data-reveal>Practical advice on ads, Google, AI and websites.</p></div>
${postCards(insights.slice(0, 3))}
<p style="margin-top:40px"><a class="btn ghost" href="/insights/">View all insights</a></p>
</div></section>

${faqSec("Questions, answered", homeFaq, "mist")}
${talk("home")}`;
add("/", layout({ path: "/", fullTitle: `${C.name} — AI-first marketing & technology agency: performance marketing, SEO, e-commerce, websites`, og: "home", title: "Marketing that performs. Technology that scales.",
  desc: "AI-first marketing and technology agency: performance marketing, social media, SEO and AI search, influencer marketing, e-commerce management, websites, ERP and custom software, AI automation, branding and video.",
  ld: [faqLd(homeFaq), ...reviewLd()], body: homeBody }));

// services index: every service by practice, then objectives → service, terms, how engagements work, questions
const svcBy = Object.fromEntries(services.map((x) => [x.slug, x]));
const needList = () => `<ul class="needs" role="list">${needs.filter(([, slug]) => svcBy[slug]).map(([q, slug]) => `<li><a class="need-row" href="/services/${slug}/" data-reveal><span class="need-q">${esc(q)}</span><span class="need-a"><b>${esc(svcBy[slug].name)}</b><small>${esc(svcBy[slug].short)}</small></span><span class="need-go" aria-hidden="true">${I.arrow}</span></a></li>`).join("")}
<li><a class="need-row unsure" href="/free-audit/" data-reveal><span class="need-q">Not sure where to start</span><span class="need-a"><b>Free growth audit</b><small>A review of your website, search visibility, social media and advertising, with written recommendations.</small></span><span class="need-go" aria-hidden="true">${I.arrow}</span></a></li></ul>`;
const wordList = () => `<dl class="words">${glossary.map(([w, d]) => `<div data-reveal><dt>${esc(w)}</dt><dd>${esc(d)}</dd></div>`).join("")}</dl>`;
add("/services/", layout({ path: "/services/", title: "Services", fullTitle: `Services — performance marketing, SEO, e-commerce, websites, software, AI automation, branding & video — ${C.name}`, og: "services",
  desc: "Ten services from Dotindot Creative: performance marketing, social media management, SEO and AI search, influencer marketing, e-commerce management, website design and development, ERP and custom software, AI automation and chatbots, branding and design, and video production.",
  crumbs: [["Home", "/"], ["Services", "/services/"]],
  ld: [crumbsLd([["Home", "/"], ["Services", "/services/"]]), { "@context": "https://schema.org", "@type": "ItemList", name: "Services", itemListElement: services.map((x, i) => ({ "@type": "ListItem", position: i + 1, url: abs(`/services/${x.slug}/`), name: x.name })) }],
  body: `${phero({ h: "Services", lead: "Ten services across three practices. Each can be engaged on its own or combined under one plan, with a fixed quotation for every engagement and month-to-month terms for ongoing work.", trail: [["Services"]] })}
<section class="sec tight" id="all"><div class="wrap">${practiceList(true)}</div></section>
<section class="sec mist" id="pick"><div class="wrap"><div class="shead">${H2("Find the right service")}<p data-reveal>Common objectives and the service that addresses each.${CHAT.enabled ? ' You can also <button class="link" type="button" data-chat="Which service do I need?">describe your requirement to Dot</button>, our assistant.' : ""}</p></div>${needList()}</div></section>
<section class="sec" id="words"><div class="wrap"><div class="shead">${H2("Terms explained")}<p data-reveal>Definitions of the terms used in our proposals and reports.</p></div>${wordList()}</div></section>
<section class="sec mist"><div class="wrap"><div class="shead">${H2("How engagements work")}<p data-reveal>Every engagement starts with a free audit and a fixed quotation. Monthly services run on month-to-month terms.</p></div>${stepsBlock()}</div></section>
${faqSec("Common questions", faqs.filter((f) => /cost|contract|working|AI/i.test(f[0])))}
${talk("services", { title: "Request a proposal", text: "Tell us about your business and objectives. A specialist replies within one working day with next steps and, where appropriate, a fixed quotation." })}` }));

// service pages: plain words first (what it is, how it works, an example), then what you get and what we need,
// then the details. Trade terms sit in the small "Also called" line and the collapsed technical list.
services.forEach((s) => {
  const others = services.filter((o) => o.slug !== s.slug && o.group === s.group).concat(services.filter((o) => o.group !== s.group)).slice(0, 3);
  const practice = (practices.find(([k]) => k === s.group) || [])[1] || "Services";
  const trail = [["Home", "/"], ["Services", "/services/"], [s.name, `/services/${s.slug}/`]];
  const ai = !!s.usecases;
  let shade = 0;
  const sec = (cls = "") => `sec${shade++ % 2 ? " mist" : ""}${cls ? " " + cls : ""}`;
  add(`/services/${s.slug}/`, layout({ path: `/services/${s.slug}/`, title: s.name, fullTitle: `${seoTitles[s.slug]} — ${C.name}`, desc: `${s.promise} ${s.short}`, og: `services-${s.slug}`, crumbs: trail,
    ld: [crumbsLd(trail), faqLd(s.faq), { "@context": "https://schema.org", "@type": "Service", name: s.name, alternateName: s.aka, serviceType: s.aka, description: s.plain, provider: { "@id": abs("/#org") }, areaServed: "Worldwide", url: abs(`/services/${s.slug}/`) }],
    body: `${phero({ h: s.name, lead: esc(s.promise), note: `${esc(practice)} · also known as ${esc(s.aka)}`, trail: [["Services", "/services/"], [s.name]], btns: `<a class="btn" href="#talk">Request a proposal</a><a class="btn ghost" href="/free-audit/">Request a free audit</a>` })}
<section class="${sec("tight")}"><div class="wrap">
<div class="plain" data-reveal><p class="label">Overview</p><p class="plain-t">${esc(s.plain)}</p></div>
<ol class="flow" aria-label="Approach">${s.flow.map(([h, t]) => `<li data-reveal><b>${esc(h)}</b><span>${esc(t[0].toUpperCase() + t.slice(1))}.</span></li>`).join("")}</ol>
<aside class="example" data-reveal><p class="label">Illustrative example</p><p>${esc(s.example)}</p></aside>
</div></section>
${ai ? `<section class="${sec()}"><div class="wrap ai-grid">
<div class="ai-copy">${H2("Example: handling an enquiry")}<p class="lead" data-reveal>The assistant responds within seconds, asks qualifying questions, books the next step and records the conversation for your team, which takes over when required.</p>
${CHAT.enabled ? '<p data-reveal style="margin-top:28px"><button class="ask-dot" type="button" data-chat="What could AI do for my business?">' + dotMark + "<span>See it working: ask Dot, the assistant on this website</span></button></p>" : ""}</div>
<div data-reveal>${aiDemo()}</div></div></section>
<section class="${sec()}"><div class="wrap"><div class="shead">${H2("Applications by function")}<p data-reveal>Most clients start with one function and extend the system month by month.</p></div>
<div class="uc-grid" data-reveal-group>${s.usecases.map(([team, items]) => `<div class="uc" data-reveal><h3>${esc(team)}</h3><ul class="check">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("")}</div></div></section>` : ""}
<section class="${sec()}"><div class="wrap two even">
<div data-reveal><h2 class="h-mid">Deliverables</h2><ul class="check" style="margin-top:24px">${s.gets.map((d) => `<li>${esc(d)}</li>`).join("")}</ul></div>
<div data-reveal><h2 class="h-mid">What we need from you</h2><ul class="ask" style="margin-top:24px">${s.needs.map((d) => `<li>${esc(d)}</li>`).join("")}</ul></div>
</div></section>
<section class="${sec()}"><div class="wrap two">
<div data-reveal>${H2("When this service fits")}<ul class="check" style="margin-top:28px">${s.fit.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>
<div data-reveal><p class="label">Timeline</p><ol class="timeline">${s.steps.map(([w, t]) => `<li><b>${esc(w)}</b><span>${esc(t)}</span></li>`).join("")}</ol></div>
</div></section>
${s.safety ? `<section class="${sec()}"><div class="wrap two">
<div>${H2("Controls and safeguards")}<div class="safe">${s.safety.map(([h, t]) => `<div data-reveal><b>${esc(h)}</b><span>${esc(t)}</span></div>`).join("")}</div></div>
<div data-reveal><p class="label">Integrations</p><ul class="int">${s.integrations.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
</div></section>` : ""}
${faqSec("Frequently asked questions", s.faq, shade++ % 2 ? "mist" : "")}
<section class="sec tight"><div class="wrap">
<details class="tech"><summary>Technical scope<i aria-hidden="true"></i></summary><div class="tech-b"><p>The same scope in technical terms, for your IT or marketing team.</p><ul>${s.technical.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div></details>
<p class="words-link">Definitions of common terms are on the <a class="link" href="/services/#words">services page</a>.</p>
<p class="label" style="margin-top:56px">Related services</p><div class="related">${others.map((o) => `<a href="/services/${o.slug}/"><b>${esc(o.name)}</b><span>${esc(o.short)}</span></a>`).join("")}</div></div></section>
${talk(`service-${s.slug}`, { pre: s.slug, title: "Request a proposal", text: `Tell us about your business and what you need from ${s.name.toLowerCase()}. A specialist replies within one working day with next steps and, where appropriate, a fixed quotation.` })}` }));
});

// clients
add("/clients/", layout({ path: "/clients/", title: "Clients", fullTitle: `Clients and testimonials — ${C.name}`, og: "clients", desc: `The businesses ${C.name} works with, what they say about us, and the industries we know best.`,
  crumbs: [["Home", "/"], ["Clients", "/clients/"]], ld: [crumbsLd([["Home", "/"], ["Clients", "/clients/"]]), ...reviewLd()],
  body: `${phero({ h: "Clients", lead: esc(PG.clients_intro || "We work with growth-focused businesses that want marketing they can measure and technology that keeps up with them."), trail: [["Clients"]] })}
<section class="sec tight"><div class="wrap">${logoWall()}<ul class="industries" data-reveal aria-label="Industries">${industries.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>${quoteBlock()}</div></section>
${cases.length ? `<section class="sec mist"><div class="wrap"><div class="shead">${H2("Selected results")}</div>${caseList()}</div></section>` : ""}
<section class="sec ${cases.length ? "" : "mist"}"><div class="wrap"><div class="shead">${H2("Why clients stay")}<p data-reveal>Month-to-month terms mean we earn every month. These are the reasons clients give us.</p></div>${whyGrid()}</div></section>
${talk("clients", { title: "Become our next success story" })}` }));

// process
const never = ["Take a percentage of your ad spend.", "Lock you into a twelve-month contract.", "Send reports made of screenshots and jargon.", "Launch anything you haven't approved.", "Hold your accounts, code or content hostage."];
add("/process/", layout({ path: "/process/", title: "How we work", fullTitle: `How we work — audit, plan, build, grow — ${C.name}`, og: "process", desc: "Audit, plan, build, grow: how Dotindot runs the first 90 days and every month after, with fixed quotations, month-to-month retainers and a live dashboard.",
  crumbs: [["Home", "/"], ["How we work", "/process/"]],
  ld: [crumbsLd([["Home", "/"], ["How we work", "/process/"]]), { "@context": "https://schema.org", "@type": "HowTo", name: "How Dotindot runs a growth engagement", step: steps.map((x, i) => ({ "@type": "HowToStep", position: i + 1, name: x.title, text: x.text })) }],
  body: `${phero({ h: "How we work", lead: "Four steps, a fixed quotation, a live dashboard and a monthly review. Simple to follow and easy to hold us to.", trail: [["How we work"]] })}
<section class="sec tight"><div class="wrap">${stepsBlock()}</div></section>
<section class="sec mist"><div class="wrap two even">
<div data-reveal>${H2("Every month, you get")}<ul class="check" style="margin-top:32px"><li>A live dashboard you can open any time.</li><li>A monthly review with the numbers, what we learned and what's next.</li><li>Fresh creative, tests and content, planned a month ahead.</li><li>One named lead who knows your account, backed by specialists.</li><li>Replies within one working day on WhatsApp or email.</li></ul></div>
<div data-reveal>${H2("What we never do")}<ul class="check" style="margin-top:32px">${never.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></div>
</div></section>
${faqSec("The fine print", faqs.filter((f) => /cost|contract|working|currenc|time zone/i.test(f[0])))}
${talk("process")}` }));

// about
add("/about/", layout({ path: "/about/", title: "About", fullTitle: `About ${C.name} — an AI-first growth agency working worldwide`, og: "about", desc: "Dotindot Creative is an AI-first marketing and technology agency headquartered in India, working with brands worldwide across marketing, e-commerce, websites, software, AI automation and creative.",
  crumbs: [["Home", "/"], ["About", "/about/"]], ld: [crumbsLd([["Home", "/"], ["About", "/about/"]]), { "@context": "https://schema.org", "@type": "AboutPage", url: abs("/about/"), about: { "@id": abs("/#org") } }],
  body: `${phero({ h: "About Dotindot", lead: "An AI-first growth agency. We bring marketers, designers and engineers together with modern AI tools to help ambitious brands grow, wherever their customers are.", trail: [["About"]] })}
<section class="sec tight"><div class="wrap two">
<div data-reveal>${H2("Who we are")}</div>
<div class="lead" data-reveal><p>Most growing businesses end up managing four or five agencies: one for ads, one for the website, one for social, a freelancer for SEO. Plans drift apart and nobody owns the result.</p><p style="margin-top:1em">${esc(C.name)} was built to fix that. One team plans and runs marketing, e-commerce, websites, business software, AI automation and creative together, and is measured on the numbers that matter to you: qualified leads, sales and cost per customer.</p><p style="margin-top:1em">The name says what we do. Every brand online starts as a dot among millions. Our job is to make yours the one people notice, remember and choose.</p></div>
</div></section>
<section class="sec mist"><div class="wrap"><div class="shead">${H2("Why brands choose us")}</div>${whyGrid()}${certStrip()}</div></section>
<section class="sec"><div class="wrap"><div class="shead">${H2("AI-first, specialist-led")}<p data-reveal>AI makes us faster and better value. Specialists make sure the work is right. This is how the work is split.</p></div>
<div class="split" data-reveal><div class="hd"><span></span><span>AI handles</span><span>Specialists decide</span></div>${aiHuman.map(([k, a, h]) => `<div class="row"><b>${esc(k)}</b><p class="ai">${esc(a)}</p><p class="hu">${esc(h)}</p></div>`).join("")}</div></div></section>
${team.length ? `<section class="sec mist"><div class="wrap"><div class="shead">${H2("Leadership")}</div>${teamGrid()}</div></section>` : ""}
<section class="sec"><div class="wrap"><div class="shead">${H2("What we believe")}</div><div class="vals" data-reveal>${values.map(([h, p]) => `<div><h3>${esc(h)}</h3><p>${esc(p)}</p></div>`).join("")}</div></div></section>
<section class="sec mist"><div class="wrap two">
<div data-reveal>${H2("Built to work across borders")}</div>
<ul class="check" data-reveal><li><b>Headquartered in India, working worldwide.</b> Senior people and sensible costs, without the overheads of a city-centre office.</li><li><b>In your time zone.</b> Daily overlap with Europe, the Middle East and Asia-Pacific; early or late calls for the Americas.</li><li><b>In your currency.</b> Quotes and invoices in ${curList}.</li><li><b>One client portal.</b> Reports, approvals and invoices in one place, with the same live numbers we see.</li></ul>
</div></section>
${talk("about", { title: "Work with us" })}` }));

// contact
add("/contact/", layout({ path: "/contact/", title: "Contact", fullTitle: `Contact ${C.name} — a specialist replies within one working day`, og: "contact", desc: "Tell Dotindot about your business. A specialist replies within one working day, by email, WhatsApp or video call, in your time zone and your currency.",
  crumbs: [["Home", "/"], ["Contact", "/contact/"]], ld: [crumbsLd([["Home", "/"], ["Contact", "/contact/"]]), faqLd(faqs.slice(1, 5)), { "@context": "https://schema.org", "@type": "ContactPage", url: abs("/contact/"), about: { "@id": abs("/#org") } },
    ...locations.map((l) => ({ "@context": "https://schema.org", "@type": "ProfessionalService", name: `${C.name}, ${l.name}`, parentOrganization: { "@id": abs("/#org") }, url: abs("/contact/"), image: abs("/assets/og.png"), address: postal(l), ...(l.phone ? { telephone: l.phone } : {}), ...(l.email ? { email: l.email } : {}) }))],
  body: `${phero({ h: "Contact", lead: "Tell us about your business and what you want to achieve. A specialist replies within one working day.", trail: [["Contact"]] })}
${talk("contact", { title: "Start a conversation", text: "Share a little about your goals, or reach us directly by email, WhatsApp or phone.", cls: "tight" }).replace('class="sec rule tight"', 'class="sec tight"')}
${officesBlock()}
<section class="sec mist"><div class="wrap"><div class="shead">${H2("Working across time zones")}<p data-reveal>Our day overlaps with Europe, the Middle East and Asia-Pacific, and we hold early or late calls for the Americas.</p></div>${clocks()}</div></section>
${faqSec("Before you write", faqs.slice(1, 7))}` }));

// free audit
const auditFaq = [["Is the audit really free?", "Yes. No payment, no obligation. You keep the report whether or not you work with us."], ["What do you need from us?", "Your website, the social accounts you use and, if you run ads, read-only access or a few screenshots."], ["How long does it take?", "About five working days from when we have what we need, followed by a 30-minute call to walk you through it."], ["Will you try to sell us something?", "We'll tell you what we would do. If you want us to do it, we'll send a fixed quotation. If not, the report is yours to use with anyone."]];
add("/free-audit/", layout({ path: "/free-audit/", title: "Free growth audit", fullTitle: `Free growth audit — website, search, social and ads review — ${C.name}`, og: "free-audit", desc: "A free review of your website, search and AI-search visibility, social accounts and ads, with a written report and a 30-minute call. No obligation.",
  crumbs: [["Home", "/"], ["Free growth audit", "/free-audit/"]], ld: [crumbsLd([["Home", "/"], ["Free growth audit", "/free-audit/"]]), faqLd(auditFaq)],
  body: `${phero({ h: "Free growth audit", lead: "An independent review of your marketing: what's working, where budget is leaking and the three changes we'd make first. You keep the report either way.", trail: [["Free growth audit"]] })}
<section class="sec tight"><div class="wrap talk">
<div data-reveal><p class="label">What you'll get</p><ul class="check"><li>Website speed, mobile experience and conversion review, with the exact fixes</li><li>Google search and AI-assistant visibility: who gets cited instead of you</li><li>Social accounts: growth, content and what competitors do better</li><li>Ad accounts: tracking, wasted spend and creative fatigue</li><li>A written report and a 30-minute call in your time zone</li></ul></div>
<div class="panel" data-reveal><h2 class="h-mid" style="margin-bottom:24px">Request your audit</h2>${leadForm("free-audit", { button: "Request my free audit", website: true })}</div>
</div></section>
${faqSec("Good questions", auditFaq, "mist")}` }));

// insights
add("/insights/", layout({ path: "/insights/", title: "Insights", fullTitle: `Insights on marketing, SEO, AI search and websites — ${C.name}`, og: "insights", desc: "Practical thinking on performance marketing, SEO and AI search, websites and automation from the Dotindot team.",
  crumbs: [["Home", "/"], ["Insights", "/insights/"]],
  ld: [crumbsLd([["Home", "/"], ["Insights", "/insights/"]]), { "@context": "https://schema.org", "@type": "Blog", name: `${C.name} insights`, url: abs("/insights/"), publisher: { "@id": abs("/#org") }, blogPost: insights.map((x) => ({ "@type": "BlogPosting", headline: x.title, url: abs(`/insights/${x.slug}/`), datePublished: x.date })) }],
  body: `${phero({ h: "Insights", lead: "Practical thinking from the work: performance marketing, search, AI and the web.", trail: [["Insights"]] })}
<section class="sec tight"><div class="wrap">${postCards(insights, "rows")}</div></section>
${talk("insights", { title: "Want this done for you?" })}` }));
insights.forEach((a) => {
  const body = mdHtml(a.body);
  const trail = [["Home", "/"], ["Insights", "/insights/"], [a.title, `/insights/${a.slug}/`]];
  const more = insights.filter((x) => x.slug !== a.slug).slice(0, 3);
  const shareImg = a.image ? `/${a.image.replace(/^\//, "")}` : existsSync(join(ROOT, `assets/og/insights-${a.slug}.jpg`)) ? `/assets/og/insights-${a.slug}.jpg` : "/assets/og.png";
  add(`/insights/${a.slug}/`, layout({ path: `/insights/${a.slug}/`, title: a.title, fullTitle: a.seo_title || undefined, desc: a.seo_description || a.summary, type: "article", og: `insights-${a.slug}`, ogImage: a.image || "", crumbs: trail,
    ld: [crumbsLd(trail), { "@context": "https://schema.org", "@type": "BlogPosting", headline: a.title, description: a.summary, datePublished: a.date, dateModified: a.updated || a.date, author: { "@type": "Organization", name: C.name, url: abs("/") }, publisher: { "@id": abs("/#org") }, mainEntityOfPage: abs(`/insights/${a.slug}/`), image: abs(shareImg) }],
    body: `<article><section class="phero"><div class="wrap">${crumbs([["Insights", "/insights/"], [`${a.minutes} min read`]])}${H1(a.title)}<p class="meta">By the ${esc(C.name)} team, <time datetime="${a.date}">${fmtDate(a.date, true)}</time></p></div></section>
<section class="sec tight"><div class="wrap"><div class="prose">${body}</div></div></section></article>
<section class="sec mist"><div class="wrap"><div class="shead">${H2("More insights")}</div>${postCards(more)}</div></section>
${talk(`insight-${a.slug}`, { title: "Want this done for you?" })}` }));
});

// free tools
const toolLd = (name, url, desc) => ({ "@context": "https://schema.org", "@type": "WebApplication", name, url: abs(url), description: desc, applicationCategory: "BusinessApplication", operatingSystem: "Any (web browser)", isAccessibleForFree: true, offers: { "@type": "Offer", price: "0", priceCurrency: "USD" }, provider: { "@id": abs("/#org") } });
const speedFaq = [["What does the speed test measure?", "It runs Google's PageSpeed Insights (Lighthouse) on your page as a mid-range phone on a mobile connection, and reports performance, accessibility, best practices and SEO scores plus Core Web Vitals such as Largest Contentful Paint."],
  ["Why does my score change between runs?", "Network and server conditions vary, so scores move by a few points. Look at the trend and the largest issues rather than a single number."],
  ["What's a good score?", "90 or above is good. 50–89 needs work. Below 50 is costing you visitors and rankings."],
  ["Do you store my website address?", "Only if you ask us to send the fix list. Otherwise the test runs between your browser and Google."]];
add("/speed-test/", layout({ path: "/speed-test/", title: "Free website speed test", fullTitle: `Free website speed test — Google PageSpeed score in 30 seconds — ${C.name}`, og: "speed-test",
  desc: "Test your website's speed for free with Google PageSpeed Insights: performance, SEO, accessibility and Core Web Vitals on mobile, plus a fix list if you want one.",
  crumbs: [["Home", "/"], ["Speed test", "/speed-test/"]], ld: [crumbsLd([["Home", "/"], ["Speed test", "/speed-test/"]]), toolLd("Website speed test", "/speed-test/", "Free mobile speed and SEO check powered by Google PageSpeed Insights."), faqLd(speedFaq)],
  body: `${phero({ h: "Website speed test", lead: "Every extra second of loading costs visitors and rankings. See where your site stands in about thirty seconds, then get the exact fixes if you want them.", trail: [["Speed test"]] })}
<section class="sec tight"><div class="wrap">${speedBlock()}</div></section>
${faqSec("Good to know", speedFaq, "mist")}` }));
add("/growth-score/", layout({ path: "/growth-score/", title: "Marketing health check", fullTitle: `Marketing health check — a 60-second assessment — ${C.name}`, og: "growth-score",
  desc: "Six questions, a score out of 100 and the three marketing changes that would make the biggest difference to your business. Free, no sign-up needed.",
  crumbs: [["Home", "/"], ["Marketing health check", "/growth-score/"]], ld: [crumbsLd([["Home", "/"], ["Marketing health check", "/growth-score/"]]), toolLd("Marketing health check", "/growth-score/", "A 60-second marketing assessment with a score out of 100 and prioritised recommendations.")],
  body: `${phero({ h: "Marketing health check", lead: "Six questions, about a minute. You'll get a score out of 100 and the changes that would make the biggest difference. No sign-up needed.", trail: [["Marketing health check"]] })}
<section class="sec tight"><div class="wrap">${quizBlock("page")}</div></section>
<section class="sec mist"><div class="wrap two"><div>${H2("What the score means")}</div><ul class="check" data-reveal><li><b>80–100:</b> strong foundations. The gains are in the details.</li><li><b>50–79:</b> solid, with a few changes that would make a noticeable difference to leads.</li><li><b>Below 50:</b> real upside. The first fixes are usually the fastest and least expensive.</li></ul></div></section>
${talk("growth-score", { title: "Want a full plan?" })}` }));

// markets
add("/markets/", layout({ path: "/markets/", title: "Markets", fullTitle: `International growth agency for the UK, Europe, North America, the Middle East and Asia-Pacific — ${C.name}`, og: "markets",
  desc: `Dotindot works with brands in ${markets.map((m) => m.country).slice(0, -1).join(", ")} and ${markets[markets.length - 1].country}, in your time zone, your currency and your market's rules.`,
  crumbs: [["Home", "/"], ["Markets", "/markets/"]], ld: [crumbsLd([["Home", "/"], ["Markets", "/markets/"]])],
  body: `${phero({ h: "Markets", lead: "One team, working in your hours, quoting in your currency and following your market's rules.", trail: [["Markets"]] })}
<section class="sec tight"><div class="wrap"><div class="mk-grid" data-reveal>${markets.map((m) => `<a href="/markets/${m.slug}/" data-tz="${m.tz}"><b>${esc(m.country)}</b><span>${esc(m.city)} <strong class="tm">--:--</strong>, invoiced in ${m.cur}</span></a>`).join("")}</div></div></section>
${talk("markets")}` }));
markets.forEach((m) => {
  const mfaq = m.faq.concat([faqs[4], faqs[6]]);
  const trail = [["Home", "/"], ["Markets", "/markets/"], [m.country, `/markets/${m.slug}/`]];
  add(`/markets/${m.slug}/`, layout({ path: `/markets/${m.slug}/`, title: `Growth agency for brands in ${m.name}`, fullTitle: `Digital marketing agency for ${m.country} brands — ads, SEO, AI search — ${C.name}`, og: `markets-${m.slug}`,
    desc: `AI-first marketing and technology agency for brands in ${m.name}: performance marketing, social media, SEO and AI search, e-commerce, websites, software and AI automation, in ${m.name} working hours, invoiced in ${m.cur}.`,
    crumbs: trail,
    ld: [crumbsLd(trail), faqLd(mfaq), { "@context": "https://schema.org", "@type": "Service", name: `Digital marketing for brands in ${m.country}`, serviceType: "Digital marketing", provider: { "@id": abs("/#org") }, areaServed: { "@type": "Country", name: m.country }, availableChannel: { "@type": "ServiceChannel", serviceUrl: abs(`/markets/${m.slug}/`) }, offers: { "@type": "Offer", priceCurrency: m.cur, description: `Fixed quotations in ${m.cur}` } }],
    body: `${phero({ h: `Marketing for brands in ${m.name}`, lead: `Performance marketing, social media, SEO and AI search, e-commerce, websites, software and AI automation for businesses in ${m.name}, in your working hours and invoiced in ${m.cur}.`, trail: [["Markets", "/markets/"], [m.country]], btns: `<a class="btn" href="#talk">Talk to us</a><a class="btn ghost" href="/free-audit/">Free growth audit</a>` })}
<section class="sec tight"><div class="wrap two">
<div data-reveal>${H2("Your hours, our hours")}<p class="lead" style="margin-top:20px">${esc(m.overlap)}</p>
<div class="clocks" style="grid-template-columns:1fr 1fr;max-width:480px;margin-top:28px"><div class="clock" data-tz="${m.tz}"><b>--:--</b><span><i></i>${esc(m.city)}</span></div><div class="clock" data-tz="Asia/Kolkata"><b>--:--</b><span><i></i>India (HQ)</span></div></div></div>
<div data-reveal><p class="label">Local know-how</p><ul class="check"><li><b>Platforms:</b> ${esc(m.platforms)}</li><li><b>Rules:</b> ${esc(m.rules)}</li><li><b>Search:</b> ${esc(m.search)}</li><li><b>Billing:</b> fixed quotations and invoices in ${m.cur}, never a percentage of your ad spend.</li></ul></div>
</div></section>
<section class="sec mist"><div class="wrap"><div class="shead">${H2(`Services for brands in ${m.name}`)}<p data-reveal>Engage one service or combine several. Every channel reports into the same live dashboard.</p></div>${practiceList(false)}</div></section>
${faqSec(`Questions from ${m.name}`, mfaq)}
${talk(`market-${m.slug}`, { title: `Let's grow your brand in ${m.name}` })}` }));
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
const careersHero = phero({ h: "Careers", lead: "Real clients around the world, modern AI tools and a team that values craft and clear thinking.", trail: [["Careers"]] });
if (JOBS) {
  const list = JOBS.length
    ? `<ul class="jobs" role="list">${JOBS.map((j) => `<li><a class="job-row" href="/careers/${j.slug}/" data-reveal><span class="job-t"><b>${esc(j.title)}</b>${j.department ? `<small>${esc(j.department)}</small>` : ""}</span><span class="job-m">${jobFacts(j).map(esc).join(" · ")}</span><span class="job-go" aria-hidden="true">${I.arrow}</span></a></li>`).join("")}</ul>`
    : `<p class="lead" data-reveal>There are no open roles right now. If you're good at what you do, send us your CV anyway: we read every one.</p>`;
  add("/careers/", layout({ path: "/careers/", title: "Careers", fullTitle: `Careers — ${JOBS.length ? `${JOBS.length} open role${JOBS.length > 1 ? "s" : ""}` : "work with us"} — ${C.name}`, og: "careers",
    desc: JOBS.length ? `Open roles at ${C.name}: ${JOBS.slice(0, 4).map((j) => j.title).join(", ")}${JOBS.length > 4 ? " and more" : ""}. Apply online with your CV.` : `Work at ${C.name}: marketing, content, engineering and AI automation. Send us your CV.`,
    crumbs: [["Home", "/"], ["Careers", "/careers/"]], ld: [crumbsLd([["Home", "/"], ["Careers", "/careers/"]])],
    body: `${careersHero}
<section class="sec tight"><div class="wrap"><p class="label">Open roles${JOBS.length ? ` · ${JOBS.length}` : ""}</p>${list}</div></section>
<section class="sec tight" id="apply"><div class="wrap apply-wrap"><div class="apply-intro">${H2(JOBS.length ? "Don't see your role?" : "Send us your CV")}<p class="lead">Tell us what you do best. When a role opens that fits, we'll get in touch.</p></div>${applyForm(null)}</div></section>` }));
  for (const j of JOBS) {
    const path = `/careers/${j.slug}/`, trail = [["Home", "/"], ["Careers", "/careers/"], [j.title, path]];
    const facts = [["Location", j.location || (j.work_mode === "remote" ? "Remote" : "")], ["Work", j.work_mode_label], ["Type", j.type_label], ["Experience", j.experience],
      ["Salary", salaryText(j.salary)], ["Openings", j.openings > 1 ? String(j.openings) : ""], ["Apply by", j.closes_on ? new Date(j.closes_on + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : ""]].filter(([, v]) => v);
    add(path, layout({ path, title: j.title, fullTitle: `${j.title}${j.location ? ` — ${j.location}` : ""} — Careers at ${C.name}`, og: "careers", kind: "job",
      desc: (j.summary || `${j.title} at ${C.name}.`).slice(0, 300), crumbs: trail, ld: [crumbsLd(trail), jobLd(j, abs(path))],
      body: `${phero({ h: j.title, lead: esc(j.summary), trail: [["Careers", "/careers/"], [j.title]], btns: `<a class="btn" href="#apply">Apply for this role</a>` })}
<section class="sec tight"><div class="wrap job-grid">
<article class="prose job-body">${mdHtml(j.description || j.summary)}${j.skills?.length ? `<h2>Skills</h2><ul class="skills" role="list">${j.skills.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</article>
<aside class="job-facts" aria-label="About the role"><dl>${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl><a class="btn" href="#apply">Apply now</a></aside>
</div></section>
<section class="sec tight" id="apply"><div class="wrap apply-wrap"><div class="apply-intro">${H2("Apply for this role")}<p class="lead">It takes two minutes. We read every application and reply to the people we'd like to meet.</p></div>${applyForm(j)}</div></section>` }));
  }
} else {
add("/careers/", layout({ path: "/careers/", title: "Careers", fullTitle: `Careers — marketing, content and engineering roles — ${C.name}`, og: "careers", desc: "Work at Dotindot: roles in performance marketing, content, engineering and AI automation, with clients around the world.",
  crumbs: [["Home", "/"], ["Careers", "/careers/"]], ld: [crumbsLd([["Home", "/"], ["Careers", "/careers/"]])],
  body: `${phero({ h: "Careers", lead: "Real clients around the world, modern AI tools and a team that values craft and clear thinking.", trail: [["Careers"]] })}
<section class="sec tight"><div class="wrap"><p class="label">Open roles</p><div class="roles">${careers.map((r) => `<div class="role" data-reveal><h3>${esc(r.title)}<span class="pl">${esc(r.place)}</span></h3><p>${esc(r.text)}</p><a class="btn sm ghost" href="mailto:${C.email}?subject=${encodeURIComponent("Application: " + r.title)}">Apply</a></div>`).join("")}</div>
<p class="lead" data-reveal style="margin-top:40px">Don't see your role? Write to <a class="link" href="mailto:${C.email}?subject=${encodeURIComponent("Open application")}">${C.email}</a> with what you do best and a link to your work.</p></div></section>` }));

}
add("/careers/applied/", layout({ path: "/careers/applied/", title: "Application received", desc: "We've received your application.", noindex: true,
  body: `<section class="phero center"><div class="wrap">${H1("Application received")}<p class="lead">Thank you. We read every application and reply to the people we'd like to meet.</p>
<div class="btns" style="margin-top:32px"><a class="btn" href="/careers/">Back to careers</a><a class="btn ghost" href="/about/">About us</a></div></div></section>` }));

// thanks, legal, 404
add("/thanks/", layout({ path: "/thanks/", title: "Thank you", desc: "We've received your message.", noindex: true,
  body: `<section class="phero center"><div class="wrap">${H1("Thank you")}<p class="lead">We've received your message. Here's what happens next.</p>
<ol class="timeline" style="margin-top:36px;max-width:640px"><li><b>Today</b><span>A specialist reads your note.</span></li><li><b>Within one working day</b><span>We reply by email or WhatsApp with a few questions or a time for a call.</span></li><li><b>Before the call</b><span>We review your website, search and social presence so the conversation is useful from the first minute.</span></li></ol>
<div class="btns" style="margin-top:40px"><a class="btn" href="/">Back to home</a><a class="btn ghost" href="/insights/">Read our insights</a></div></div></section>` }));
const LEGAL_VARS = { name: C.name, email: C.email, domain: C.domain.replace(/^https?:\/\//, "") };
const legal = (key, h, desc, fullTitle) => add(`/${key}/`, layout({ path: `/${key}/`, title: h, fullTitle, desc,
  body: `${phero({ h })}<section class="sec tight"><div class="wrap prose">
<p class="meta" style="margin-top:0">Last updated ${fmtDate(PG[`${key}_updated`] || "2026-11-09", true)}</p>
${mdHtml(PG[key] || PAGES0[key], LEGAL_VARS)}</div></section>` }));
legal("privacy", "Privacy policy", "What Dotindot collects through this website and the chat assistant, why, and how to ask us to change or delete it.", `Privacy policy — ${C.name}`);
legal("terms", "Terms of use", "Terms of use for the Dotindot website: what the content is for, what we promise and who owns what.", `Terms of use — ${C.name}`);
add("/404.html", layout({ path: "/404.html", title: "Page not found", desc: "That page doesn't exist.", noindex: true,
  body: `<section class="phero center"><div class="wrap">${H1("Page not found")}<p class="lead">The page you're looking for has moved or no longer exists.</p><div class="btns"><a class="btn" href="/">Back to home</a><a class="btn ghost" href="/services/">Our services</a><a class="btn ghost" href="/contact/">Contact us</a></div></div></section>` }));

// ---------- write ----------
rmSync(OUT, { recursive: true, force: true });
mkdirSync(join(OUT, "assets/fonts"), { recursive: true });
for (const f of ["favicon.svg", "app-icon.svg", "icon-192.png", "icon-512.png", "og.png", "wordmark-color.svg", "wordmark-white.svg", "mark-color.svg"]) cpSync(join(ROOT, "assets", f), join(OUT, "assets", f));
for (const f of ["favicon.ico", "apple-touch-icon.png"]) cpSync(join(ROOT, "assets", f), join(OUT, f)); // browsers and iOS ask for these at the root
cpSync(join(ROOT, "assets/fonts"), join(OUT, "assets/fonts"), { recursive: true });
if (existsSync(join(ROOT, "assets/og"))) cpSync(join(ROOT, "assets/og"), join(OUT, "assets/og"), { recursive: true });
for (const d of ["clients", "team"]) if (existsSync(join(ROOT, "assets", d))) cpSync(join(ROOT, "assets", d), join(OUT, "assets", d), { recursive: true });
if (existsSync(MEDIA)) cpSync(MEDIA, join(OUT, "media"), { recursive: true }); // editor uploads (the app also serves them live at /media/)
writeFileSync(join(OUT, SITE_JS), JS); writeFileSync(join(OUT, LENIS_JS), LENIS); writeFileSync(join(OUT, MAP_JSON), MAP);

function relativise(html, p) {
  if (!PREVIEW) return html;
  const depth = p.split("/").length - 2;
  const pre = depth > 0 ? "../".repeat(depth) : "./";
  return html.replace(/(href|src|data-map)="\/((?!\/)[^"#?]*)([#?][^"]*)?"/g, (m, attr, path, tail) => {
    if (/^(assets|media)\//.test(path) || /\.[a-z0-9]{2,12}$/i.test(path)) return `${attr}="${pre}${path}${tail || ""}"`;
    return `${attr}="${pre}${path}${path && !path.endsWith("/") ? "/" : ""}index.html${tail || ""}"`;
  }).replace(/url\(\{\{R\}\}/g, `url(${pre}`).replace(/\{\{R\}\}/g, pre).replace(/data-next="\/([^"]*)"/g, (m, path) => `data-next="${pre}${path}index.html"`);
}
for (const [p, h] of pages) {
  let html = h;
  html = PREVIEW ? relativise(html, p) : html.replace(/\{\{R\}\}/g, "/");
  const file = p.endsWith(".html") ? join(OUT, p) : join(OUT, p, "index.html");
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, html);
}

const live = pages.map(([p]) => p).filter((p) => !p.endsWith(".html") && p !== "/thanks/" && p !== "/careers/applied/");
writeFileSync(join(OUT, "sitemap.xml"), `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${live.map((p) => `<url><loc>${abs(p)}</loc><lastmod>${today}</lastmod><changefreq>${p === "/" ? "weekly" : "monthly"}</changefreq><priority>${p === "/" ? "1.0" : p.split("/").length <= 3 ? "0.8" : "0.6"}</priority></url>`).join("\n")}\n</urlset>\n`);
{
  const rules = "Allow: /\nDisallow: /app/\nDisallow: /api/\nDisallow: /thanks/\n";
  const ai = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot", "PerplexityBot", "Google-Extended", "Applebot-Extended"];
  writeFileSync(join(OUT, "robots.txt"), `User-agent: *\n${rules}\n# AI assistants are welcome. Start at /llms.txt\n${ai.map((b) => `User-agent: ${b}\n`).join("")}${rules}\nSitemap: ${abs("/sitemap.xml")}\n`);
}
const LLMS = `# ${C.name}\n\n> ${C.name} (dotindot) is an AI-first growth agency headquartered in India that works with brands worldwide. Services: ${services.map((s) => `${lc(s.name)} (${s.aka})`).join(", ")}. Quotes and invoices in ${curList}. Contact: ${C.email}.${locations.length ? ` Offices: ${locations.map((l) => [l.name, l.city].filter((v, i, a) => v && a.indexOf(v) === i).join(", ")).join("; ")}.` : ""}\n\nHow it works: a free growth audit, a fixed quotation (never a percentage of ad spend), month-to-month retainers, a live client dashboard and a monthly review. AI handles drafting, monitoring and analysis; people make every client-facing decision.\n\n## Services\n${services.map((s) => `- [${s.name}](${abs(`/services/${s.slug}/`)}): ${s.short}`).join("\n")}\n\n## Company\n- [About](${abs("/about/")}): who we are and how we're set up\n- [Clients](${abs("/clients/")}): who we work with${clients.length ? " (" + clients.map((c) => c.name).join(", ") + ")" : ""}\n- [How we work](${abs("/process/")}): audit, plan, build, grow\n- [Free growth audit](${abs("/free-audit/")}): what's included and how to request one\n- [Contact](${abs("/contact/")})\n- [Careers](${abs("/careers/")})\n\n## Markets\n${markets.map((m) => `- [${m.country}](${abs(`/markets/${m.slug}/`)}): marketing for brands in ${m.name}, invoiced in ${m.cur}`).join("\n")}\n\n## Free tools\n- [Website speed test](${abs("/speed-test/")}): Google PageSpeed score and Core Web Vitals in about 30 seconds\n- [Marketing health check](${abs("/growth-score/")}): a 60-second marketing assessment\n\n## Insights\n${insights.map((a) => `- [${a.title}](${abs(`/insights/${a.slug}/`)}): ${a.summary}`).join("\n")}\n${JOBS && JOBS.length ? `\n## Careers\n${JOBS.map((j) => `- [${j.title}](${abs(`/careers/${j.slug}/`)}): ${jobFacts(j).join(", ")}`).join("\n")}\n` : ""}\n## Optional\n- [Full text of the site](${abs("/llms-full.txt")})\n`;
writeFileSync(join(OUT, "llms.txt"), (PG.llms || "").trim() ? PG.llms.trim() + "\n" : LLMS);
const strip = (h) => h.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<header[\s\S]*?<\/header>|<footer[\s\S]*?<\/footer>|<svg[\s\S]*?<\/svg>|<template[\s\S]*?<\/template>|<span aria-hidden="true">[\s\S]*?<\/span><\/h[12]>/g, (m) => (m.startsWith("<span aria-hidden") ? "" : "")).replace(/<div class="mnav"[\s\S]*?<\/nav>/g, "").replace(/<h([1-3])[^>]*>/g, (m, n) => `\n${"#".repeat(+n)} `).replace(/<li[^>]*>/g, "\n- ").replace(/<\/p>|<\/h[1-3]>|<br\s*\/?>|<\/summary>/g, "\n").replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/[ \t]+/g, " ").replace(/\n\s*\n\s*\n+/g, "\n\n").trim();
writeFileSync(join(OUT, "llms-full.txt"), `# ${C.name} — full site text\n` + pages.filter(([p]) => live.includes(p)).map(([p, h]) => `\n\n---\nURL: ${abs(p)}\n\n${strip(h)}`).join(""));
writeFileSync(join(OUT, "humans.txt"), `/* TEAM */\nAgency: ${C.name}${team.length ? "\n" + team.map((p) => `${p.role}: ${p.name}`).join("\n") : ""}\nContact: ${C.email}\nFrom: India, working worldwide\n\n/* SITE */\nLast update: ${today}\nStandards: HTML, CSS, a little JavaScript\nFonts: Schibsted Grotesk\n`);
mkdirSync(join(OUT, ".well-known"), { recursive: true });
writeFileSync(join(OUT, ".well-known/security.txt"), `Contact: mailto:${C.email}\nExpires: ${new Date(Date.now() + 365 * 864e5).toISOString().slice(0, 10)}T00:00:00.000Z\nPreferred-Languages: en\nCanonical: ${abs("/.well-known/security.txt")}\n`);
// for the app: the page list (Website → SEO), the generated llms.txt (Website → Pages) and what the chat assistant may say
if (!PREVIEW) writeFileSync(join(ROOT, "site-index.json"), JSON.stringify({
  built_at: new Date().toISOString(), pages: INDEX, llms_generated: LLMS,
  knowledge: {
    name: C.name, domain: C.domain, tagline: "Marketing that performs. Technology that scales.",
    about: "AI-first marketing and technology agency headquartered in India, working with brands worldwide. One team plans and runs marketing, e-commerce, websites, business software, AI automation and creative together, measured on qualified leads, sales and cost per customer.",
    services: services.map((x) => ({ name: x.name, also_called: x.aka, in_simple_words: x.plain, short: x.short, you_get: x.gets, we_need_from_you: x.needs, url: abs(`/services/${x.slug}/`) })),
    needs_to_service: needs.map(([q, slug]) => ({ customer_says: q, service: svcBy[slug]?.name })),
    words_explained: Object.fromEntries(glossary),
    how_we_work: steps.map((x) => `${x.title} (${x.when}): ${x.text}`), why_us: whyUs.map(([h, t]) => `${h}: ${t}`), faqs,
    markets: markets.map((m) => ({ country: m.country, city: m.city, currency: m.cur, url: abs(`/markets/${m.slug}/`) })), currencies: CURS,
    industries, clients: clients.map((c) => [c.name, c.industry].filter(Boolean).join(" — ")),
    offices: locations.map((l) => ({ name: l.name, address: [l.address.replace(/\n/g, ", "), l.city, l.country].filter(Boolean).join(", "), phone: l.phone || "", email: l.email || "", hours: l.hours || "" })),
    contact: { email: C.email, phone: C.phoneDisplay || C.phone, whatsapp: C.whatsapp ? `https://wa.me/${C.whatsapp}` : "" },
    links: { audit: abs("/free-audit/"), contact: abs("/contact/"), speed_test: abs("/speed-test/"), health_check: abs("/growth-score/"), insights: abs("/insights/") },
    insights: insights.map((x) => ({ title: x.title, url: abs(`/insights/${x.slug}/`), summary: x.summary })),
    careers: { url: abs("/careers/"), open_roles: (JOBS || []).map((j) => ({ title: j.title, team: j.department, where: jobFacts(j).join(", "), url: abs(`/careers/${j.slug}/`) })) },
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
RewriteRule ^work/?$ /process/ [L,R=301]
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
