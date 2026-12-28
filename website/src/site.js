/* dotindot.in — one small script, no framework: photographs, menus, clocks, the free tools, the assistant, and forms
   that post straight into the app's sales pipeline. Every page works as plain HTML without it. */
(function () {
  "use strict";
  var CFG = window.__DD || {};
  var root = document.documentElement;
  var reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var $ = function (s, el) { return (el || document).querySelector(s); };
  var $$ = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };
  window.__ddReady = true;

  /* ---------------- photographs: uncovered when they are loaded and in view ---------------- */
  var watch = function (els, fn, margin) {
    if (!window.IntersectionObserver) return els.forEach(fn);
    var io = new IntersectionObserver(function (list) { list.forEach(function (e) { if (e.isIntersecting) { io.unobserve(e.target); fn(e.target); } }); }, { rootMargin: margin || "0px 0px -12% 0px" });
    els.forEach(function (el) { io.observe(el); });
  };
  var uncover = function (ph) {
    var img = $("img", ph), done = function () { ph.classList.add("in"); };
    if (!img || img.complete) return done();
    img.addEventListener("load", done); img.addEventListener("error", done);
  };
  /* asked for some way ahead, so that a picture is there when its turn comes */
  watch($$(".ph"), function (ph) { var img = $("img", ph); if (img) img.loading = "eager"; }, "900px 400px");
  watch($$(".ph").filter(function (ph) { return !ph.closest(".strip"); }), uncover);

  /* ---------------- the line at the top of the home page: it draws itself, and each station plays when it is seen ---------------- */
  $$(".strip").forEach(function (l) {
    var t0 = 0;
    requestAnimationFrame(function () { requestAnimationFrame(function () { l.classList.add("go"); t0 = Date.now(); }); });
    watch($$(".stn", l), function (li) {
      if (t0 && Date.now() - t0 > 600) li.style.setProperty("--k", 0);      // pushed into view later, on a phone
      uncover($(".ph", li)); li.classList.add("on");
    }, "0px -18% 0px 0px");
  });

  /* ---------------- menus: open on hover, click, Enter or Space; close on Esc, click away or when focus leaves ---------------- */
  var subs = $$(".has-sub"), fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
  function setSub(li, open) {
    if (open) subs.forEach(function (o) { if (o !== li) setSub(o, false); });
    li.classList.toggle("open", open); $(".nav-link", li).setAttribute("aria-expanded", open ? "true" : "false");
  }
  subs.forEach(function (li) {
    var btn = $(".nav-link", li), t = null, byHover = 0;
    btn.addEventListener("click", function () { setSub(li, !li.classList.contains("open") || Date.now() - byHover < 350); });
    if (fine) {
      li.addEventListener("mouseenter", function () { clearTimeout(t); if (!li.classList.contains("open")) byHover = Date.now(); setSub(li, true); });
      li.addEventListener("mouseleave", function () { t = setTimeout(function () { setSub(li, false); }, 160); });
    }
    li.addEventListener("focusout", function (e) { if (e.relatedTarget && !li.contains(e.relatedTarget)) setSub(li, false); });
  });
  document.addEventListener("click", function (e) { subs.forEach(function (li) { if (!li.contains(e.target)) setSub(li, false); }); });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    subs.forEach(function (li) { if (li.classList.contains("open")) { setSub(li, false); $(".nav-link", li).focus(); } });
  });

  /* ---------------- solutions on the home page: the scene follows the reading, or the pointer ---------------- */
  $$("[data-solx]").forEach(function (box) {
    var links = $$("a[data-n]", box), scenes = $$(".scene", box), view = $(".solx-view", box), now = 0, chosen = 0, near = false, due = false;
    function show(i) {
      if (i === now || !scenes[i]) return;
      var s = scenes[i];
      links[now].classList.remove("on"); links[i].classList.add("on");
      scenes.forEach(function (x, k) { x.classList.remove("play", "back", "on"); x.classList.toggle("was", k === now); });
      $(".ph", s) && $(".ph", s).classList.add("in");
      void s.offsetWidth; s.classList.add("on", "play"); if (i < now) s.classList.add("back");
      now = i;
    }
    /* the line one reads on: near the top of the window for the first one, near its foot for the last, so that the picture stays in place meanwhile */
    function follow() {
      due = false; if (!near || Date.now() - chosen < 900) return;
      var vh = innerHeight, wide = innerWidth >= 1000, mid = links.map(function (a) { var r = a.getBoundingClientRect(); return r.top + r.height / 2; });
      var a = wide ? 0.4 : 0.56, b = wide ? 0.82 : 0.56, first = mid[0], span = mid[mid.length - 1] - first - (b - a) * vh;
      var q = span > 0 ? Math.min(1, Math.max(0, (a * vh - first) / span)) : 0, line = (a + (b - a) * q) * vh, best = 0;
      mid.forEach(function (y, i) { if (Math.abs(y - line) < Math.abs(mid[best] - line)) best = i; });
      show(best);
    }
    if (window.IntersectionObserver) new IntersectionObserver(function (l) { near = l[0].isIntersecting; follow(); }).observe(box); else near = true;
    addEventListener("scroll", function () { if (near && !due) { due = true; requestAnimationFrame(follow); } }, { passive: true });
    links.forEach(function (a, i) {
      var pick = function () { chosen = Date.now(); show(i); };
      a.addEventListener("focus", pick);
      if (fine) a.addEventListener("mousemove", function (e) { if (e.movementX || e.movementY) pick(); });
    });
    view && watch([view], function () { scenes[0].classList.add("on"); });
  });

  /* ---------------- example conversations: the messages arrive one after the other ---------------- */
  watch($$(".demo"), function (d) { d.classList.add("live"); }, "0px 0px -30% 0px");

  /* ---------------- phone menu ---------------- */
  var menu = $("#mnav"), burger = $(".burger"), lastFocus = null;
  function openMenu() {
    lastFocus = document.activeElement; menu.classList.add("open"); burger.setAttribute("aria-expanded", "true");
    root.style.overflow = "hidden"; $(".mnav-close", menu).focus();
  }
  function closeMenu() {
    if (!menu || !menu.classList.contains("open")) return;
    menu.classList.remove("open"); burger.setAttribute("aria-expanded", "false"); root.style.overflow = "";
    if (lastFocus) lastFocus.focus({ preventScroll: true });
  }
  if (menu && burger) {
    burger.addEventListener("click", openMenu);
    $(".mnav-close", menu).addEventListener("click", closeMenu);
    $$("a", menu).forEach(function (a) { a.addEventListener("click", closeMenu); });
    menu.addEventListener("keydown", function (e) {
      if (e.key === "Escape") return closeMenu();
      if (e.key !== "Tab") return;
      var f = $$("a[href], button, summary", menu).filter(function (x) { return x.offsetParent; }), first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    matchMedia("(min-width:1120px)").addEventListener("change", closeMenu);
  }

  /* ---------------- where in the world is the visitor? (time zone only, never sent anywhere) ---------------- */
  var tz = "UTC"; try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch (e) {}
  var CUR = (function () {
    if (/Kolkata|Calcutta/.test(tz)) return "INR";
    if (/London|Belfast|Guernsey|Jersey|Isle_of_Man/.test(tz)) return "GBP";
    if (/Dubai|Muscat/.test(tz)) return "AED";
    if (/Singapore/.test(tz)) return "SGD";
    if (/^Australia\//.test(tz)) return "AUD";
    if (/Bangkok/.test(tz)) return "THB";
    if (/Tokyo/.test(tz)) return "JPY";
    if (/Toronto|Vancouver|Edmonton|Winnipeg|Halifax|Regina|St_Johns|Montreal/.test(tz)) return "CAD";
    if (/^Europe\//.test(tz)) return "EUR";
    return "USD";
  })();
  var BUDGETS = {
    USD: ["Under $1,500", "$1,500 – $5,000", "$5,000 – $15,000", "$15,000+"],
    GBP: ["Under £1,200", "£1,200 – £4,000", "£4,000 – £12,000", "£12,000+"],
    EUR: ["Under €1,400", "€1,400 – €4,500", "€4,500 – €14,000", "€14,000+"],
    AED: ["Under AED 5,500", "AED 5,500 – 18,000", "AED 18,000 – 55,000", "AED 55,000+"],
    SGD: ["Under S$2,000", "S$2,000 – 6,500", "S$6,500 – 20,000", "S$20,000+"],
    AUD: ["Under A$2,300", "A$2,300 – 7,500", "A$7,500 – 23,000", "A$23,000+"],
    CAD: ["Under C$2,000", "C$2,000 – 7,000", "C$7,000 – 20,000", "C$20,000+"],
    INR: ["Under ₹1 lakh", "₹1 – 4 lakh", "₹4 – 12 lakh", "₹12 lakh+"],
    THB: ["Under ฿50,000", "฿50,000 – 170,000", "฿170,000 – 500,000", "฿500,000+"],
    JPY: ["Under ¥230,000", "¥230,000 – 750,000", "¥750,000 – 2,300,000", "¥2,300,000+"],
  };
  $$("select[data-budget]").forEach(function (sel) {
    var b = BUDGETS[CUR] || BUDGETS.USD, keep = sel.options[0];
    sel.innerHTML = ""; sel.appendChild(keep);
    b.forEach(function (t) { var o = document.createElement("option"); o.textContent = t + " a month"; o.value = t + " /month"; sel.appendChild(o); });
    var o = document.createElement("option"); o.textContent = "A one-off project"; o.value = "One-off project"; sel.appendChild(o);
  });

  /* ---------------- clocks ---------------- */
  var fmt = {};
  function timeIn(zone) {
    try { fmt[zone] = fmt[zone] || new Intl.DateTimeFormat("en-GB", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: zone }); return fmt[zone].format(new Date()).toLowerCase(); }
    catch (e) { return ""; }
  }
  function hourIn(zone) { try { return +new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: false, timeZone: zone }).format(new Date()); } catch (e) { return 12; } }
  function tick() {
    $$("[data-tz]").forEach(function (el) {
      var z = el.getAttribute("data-tz"), b = $(".tm", el) || $("b", el); if (b) b.textContent = timeIn(z);
      var h = hourIn(z); el.classList.toggle("awake", h >= 9 && h < 19);
    });
  }
  if ($("[data-tz]")) { tick(); setInterval(tick, 20000); }

  /* ---------------- marketing health check ---------------- */
  var esc = function (s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); };
  var ringOf = function (score, col, stroke) {
    var C2 = 2 * Math.PI * 52;
    return '<div class="ring"><svg viewBox="0 0 120 120" aria-hidden="true"><circle cx="60" cy="60" r="52" fill="none" stroke="#d9e0ea" stroke-width="' + stroke + '"/><circle cx="60" cy="60" r="52" fill="none" stroke="' + col + '" stroke-width="' + stroke + '" stroke-dasharray="' + (C2 * score / 100).toFixed(1) + " " + C2.toFixed(1) + '"/></svg><b>' + score + "</b></div>";
  };
  var colOf = function (n, good, mid) { return n >= good ? "#15803d" : n >= mid ? "#fe7b1b" : "#b42318"; };
  $$(".quiz").forEach(function (qz) {
    var data; try { data = JSON.parse($(".qz-data", qz).textContent); } catch (e) { return; }
    var body = $(".qz-body", qz), bar = $(".qz-bar i", qz), count = $(".qz-count", qz), ans = [], id = qz.getAttribute("data-quiz");
    function show(i) {
      bar.style.width = (i / data.length * 100) + "%"; count.textContent = (i + 1) + " of " + data.length;
      body.innerHTML = '<p class="qz-q">' + esc(data[i].q) + '</p><div class="qz-opts">' + data[i].a.map(function (a, k) { return '<button type="button" data-k="' + k + '">' + esc(a[0]) + "</button>"; }).join("") + "</div>";
      $$("button", body).forEach(function (b) {
        b.addEventListener("click", function () {
          var k = +b.getAttribute("data-k");
          ans[i] = { p: data[i].a[k][1], fix: data[i].fix };
          b.classList.add("picked");
          setTimeout(function () { i + 1 < data.length ? show(i + 1) : result(); }, reduce ? 0 : 220);
        });
      });
      if (i > 0) { var f = $("button", body); f && f.focus({ preventScroll: true }); }
    }
    function result() {
      bar.style.width = "100%"; count.textContent = "Done";
      var sum = ans.reduce(function (a, x) { return a + x.p; }, 0), score = Math.round(sum / (data.length * 3) * 100);
      var verdict = score >= 80 ? "Strong foundations. What is left to gain is in the details." : score >= 50 ? "Solid, with clear room to grow." : "There is a lot to gain. The first fixes are usually the quickest.";
      var fixes = ans.filter(function (x) { return x.p < 3; }).sort(function (a, b) { return a.p - b.p; }).slice(0, 3);
      body.innerHTML = '<div class="qz-result" tabindex="-1">' + ringOf(score, colOf(score, 80, 50), 9) + "<div>" +
        '<p class="qz-verdict">' + verdict + "</p>" + (fixes.length ? '<p style="margin-top:10px">These changes would make the biggest difference:</p><ol class="qz-fixes">' + fixes.map(function (x) { return "<li>" + esc(x.fix) + "</li>"; }).join("") + "</ol>" : '<p style="margin:10px 0 22px">You have the basics covered. An audit will find the finer points.</p>') +
        '<form class="inline-form" data-lead="health-check-' + id + '" data-mini novalidate><label class="sr" for="qz-mail-' + id + '">Your email</label><input id="qz-mail-' + id + '" name="contact" type="email" inputmode="email" autocomplete="email" placeholder="you@company.com"><input type="hidden" name="interest" value="Marketing health check"><input type="hidden" name="score" value="' + score + '/100"><button class="btn" type="submit">Send me a plan</button><p class="status" role="status" aria-live="polite"></p></form>' +
        '<p style="margin-top:16px"><button type="button" class="link qz-again">Start again</button></p></div></div>';
      $(".qz-again", body).addEventListener("click", function () { ans = []; show(0); });
      $(".qz-result", body).focus({ preventScroll: true });
    }
    show(0);
  });

  /* ---------------- website speed test (Google PageSpeed Insights) ---------------- */
  var LOADING = ["Asking Google for a test", "Loading your site on a mid-range phone", "Measuring when the main content appears", "Checking whether the page jumps while loading", "Reviewing the search basics", "Almost done"];
  $$("[data-speed]").forEach(function (box) {
    var form = $(".sp-form", box), out = $(".sp-out", box);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var raw = form.elements.url.value.trim(); if (!raw) { form.elements.url.focus(); return; }
      var url = /^https?:\/\//i.test(raw) ? raw : "https://" + raw;
      try { url = new URL(url).href; if (!/\./.test(new URL(url).hostname)) throw 0; } catch (er) { out.innerHTML = '<p class="sp-load">That doesn\'t look like a web address. Try something like yourbrand.com</p>'; return; }
      var btn = $("button", form); btn.disabled = true;
      var li = 0; out.innerHTML = '<p class="sp-load">' + LOADING[0] + "…</p>";
      var tickL = setInterval(function () { li = Math.min(li + 1, LOADING.length - 1); var sp = $(".sp-load", out); if (sp) sp.textContent = LOADING[li] + "…"; }, 3600);
      var api = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed?strategy=mobile&category=performance&category=accessibility&category=best-practices&category=seo&url=" + encodeURIComponent(url) + (CFG.psiKey ? "&key=" + encodeURIComponent(CFG.psiKey) : "");
      var ctl = window.AbortController ? new AbortController() : null, to = setTimeout(function () { ctl && ctl.abort(); }, 70000);
      var finish = function () { clearInterval(tickL); clearTimeout(to); btn.disabled = false; };
      var capture = function (label, extra) {
        return '<form class="inline-form" data-lead="speed-test" data-mini novalidate style="margin-top:20px"><label class="sr" for="sp-mail">Your email</label><input id="sp-mail" name="contact" type="email" inputmode="email" autocomplete="email" placeholder="you@company.com"><input type="hidden" name="interest" value="Website speed fixes"><input type="hidden" name="website" value="' + esc(url) + '">' + (extra || "") + '<button class="btn" type="submit">' + label + '</button><p class="status" role="status" aria-live="polite"></p></form>';
      };
      fetch(api, ctl ? { signal: ctl.signal } : {}).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }).then(function (j) {
        finish();
        var L = j.lighthouseResult, c = L.categories, au = L.audits;
        var sc = [["performance", "Speed"], ["seo", "Search basics"], ["accessibility", "Accessibility"], ["best-practices", "Good practice"]].map(function (x) { return [x[1], Math.round((c[x[0]] && c[x[0]].score || 0) * 100)]; }), perf = sc[0][1];
        var met = [["largest-contentful-paint", "Main content visible after"], ["total-blocking-time", "Page blocked for"], ["cumulative-layout-shift", "Layout shift"], ["speed-index", "Speed index"]].map(function (x) { return au[x[0]] ? "<span>" + x[1] + " <b>" + esc(au[x[0]].displayValue || "") + "</b></span>" : ""; }).join("");
        out.innerHTML = '<div class="sp-scores">' + sc.map(function (x) { return '<div class="sp-score">' + ringOf(x[1], colOf(x[1], 90, 50), 10) + "<span>" + x[0] + "</span></div>"; }).join("") + "</div>" +
          '<div class="sp-metrics">' + met + "</div>" +
          '<p class="sp-verdict">' + (perf >= 90 ? "Fast. The rest of your marketing can build on it." : perf >= 50 ? "There is room to improve. Visitors with a slow connection may leave before the page has loaded." : "Slow. Visitors are likely to leave before they see what you offer.") + "</p>" +
          capture("Send me the list of fixes", '<input type="hidden" name="scores" value="' + sc.map(function (x) { return x[0] + " " + x[1]; }).join(", ") + '">');
      }).catch(function () {
        finish();
        out.innerHTML = '<p class="sp-verdict">Google\'s test is busy at the moment. Leave your email and we will run it for you and send the results.</p>' + capture("Send me the results");
      });
    });
  });

  /* ---------------- Dot, the assistant ----------------
     Answers questions through /api/chat (the app: AI when connected, a short guided conversation otherwise) and hands the visitor
     to a specialist as a lead. If the app can't be reached it carries on as a guided form and sends the lead the way the contact
     forms do. The conversation survives page changes for the rest of the visit. */
  var CH = CFG.chat;
  if (CH && window.fetch) {
    var CK = "dd_chat", st0 = function () { return { sid: "", msgs: [], chips: [], local: false, at: 0, lead: false, slots: {} }; }, st = st0();
    try { var saved = JSON.parse(sessionStorage.getItem(CK) || "null"); if (saved) st = Object.assign(st, saved); } catch (e) {}
    var keep = function () { st.at = Date.now(); try { sessionStorage.setItem(CK, JSON.stringify(Object.assign({}, st, { msgs: st.msgs.slice(-40) }))); } catch (e) {} };
    var bot = CH.name || "Dot", LINKS = CH.links || {};
    var greet = CH.greeting || "Ask me about our services, our solutions or our terms, or tell me what you need. You can write in English, Tamil, Hindi or another Indian language.";
    var FACE = '<svg class="dface" viewBox="0 0 140 179" aria-hidden="true"><path class="d-body" d="M0 0H50.5A89.5 89.5 0 0 1 50.5 179H0Z"/><circle class="d-white" cx="52.5" cy="89.5" r="36"/><circle class="d-pupil" cx="52.5" cy="89.5" r="15.5"/></svg>';
    var svg = function (d) { return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + "</svg>"; };
    var GO = svg('<path d="m9 6 6 6-6 6"/>'), RESET = svg('<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>'), CLOSE = svg('<path d="M6 6l12 12M18 6L6 18"/>'), SEND = svg('<path d="M12 19V5M6 11l6-6 6 6"/>');
    var STARTERS = [["Can AI answer our WhatsApp enquiries?", "Can AI answer our WhatsApp enquiries?"], ["What can be automated in our company?", "What can be automated in our company?"], ["We want more enquiries", "We want more enquiries and sales"],
      ["We need a website or an online store", "We need a website or an online store"], ["We need an ERP or business software", "We need an ERP or business software"], ["What does it cost?", "What does it cost?"]];
    var fab, panel, log, chipBox, ta, sendBtn, busy = false;

    var linkFor = function (u) {
      try { var url = new URL(u, location.href), path = url.pathname.replace(/index\.html$/, ""); if (LINKS[path] && (url.host === location.host || /dotindot\.in$/.test(url.host))) return LINKS[path]; } catch (e) {}
      return null;
    };
    function render(text) { // links to our own pages become buttons under the message; others stay in the text
      var cards = [];
      var html = esc(text).replace(/(https?:\/\/[^\s<]+[^\s<.,;:!?)])/g, function (u) {
        var L = linkFor(u.replace(/&amp;/g, "&"));
        if (L) { if (!cards.some(function (c) { return c[1] === L[1]; })) cards.push(L); return "\u0001"; }
        return '<a href="' + u + '" target="_blank" rel="noopener">' + u.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "") + "</a>";
      }).replace(/:\s*\u0001/g, ".").replace(/\s*\u0001/g, "").replace(/\s+([.,!?])/g, "$1").replace(/:\s*$/, ".").replace(/\n/g, "<br>").trim();
      return { html: html, cards: cards };
    }
    function addMsg(role, text) {
      var el = document.createElement("div"); el.className = "msg " + role; el.dir = "auto"; // Urdu runs from right to left
      if (role === "bot") {
        var R = render(text); el.innerHTML = R.html; log.appendChild(el);
        if (R.cards.length) { var w = document.createElement("div"); w.className = "chat-links"; w.innerHTML = R.cards.map(function (c) { return '<a href="' + c[1] + '"><span>' + esc(c[0]) + "</span>" + GO + "</a>"; }).join(""); log.appendChild(w); }
      } else { el.innerHTML = esc(text).replace(/\n/g, "<br>"); log.appendChild(el); }
      log.scrollTop = log.scrollHeight;
    }
    function setChips(list) {
      chipBox.innerHTML = ""; st.chips = list || [];
      (list || []).forEach(function (c) { var b = document.createElement("button"); b.type = "button"; b.textContent = c; b.addEventListener("click", function () { send(c); }); chipBox.appendChild(b); });
    }
    function typing(on) {
      var t = $(".typing", log); if (t) t.remove();
      if (on) { t = document.createElement("div"); t.className = "typing"; t.setAttribute("aria-label", bot + " is typing"); t.innerHTML = "<i></i><i></i><i></i>"; log.appendChild(t); log.scrollTop = log.scrollHeight; }
    }
    function card() {
      if ($(".chat-card", log)) return;
      var f = document.createElement("form"); f.className = "chat-card"; f.noValidate = true;
      f.innerHTML = '<p>Leave your details and a specialist will reply within one working day.</p><label class="sr" for="cc-n">Your name</label><input id="cc-n" name="n" autocomplete="name" placeholder="Your name"><label class="sr" for="cc-v">Email or WhatsApp number</label><input id="cc-v" name="v" autocomplete="email" placeholder="Email or WhatsApp number"><span class="err" role="alert"></span><div class="row"><button class="btn sm" type="submit">Send</button><button class="btn sm ghost" type="button">Not now</button></div>';
      log.appendChild(f); log.scrollTop = log.scrollHeight;
      $(".ghost", f).addEventListener("click", function () { f.remove(); });
      f.addEventListener("submit", function (e) {
        e.preventDefault();
        var n = f.n.value.trim(), v = f.v.value.trim(), er = $(".err", f);
        if (!/@/.test(v) && v.replace(/\D/g, "").length < 8) { er.textContent = "Add an email address, or a phone number with the country code."; f.v.focus(); return; }
        f.remove(); send(null, { name: n, value: v });
      });
      setTimeout(function () { f.n.focus(); }, 50);
    }
    // asked for a name, people often type a question or "no" instead: that isn't their name
    function nameIn(t) {
      var v = t.trim().replace(/^(hi|hello|hey)[,!. ]+/i, "").replace(/^(i am|i'm|im|this is|my name is|it's|its)\s+/i, "").replace(/\s+(from|here)\b.*$/i, "").replace(/[ .,!]+$/, "");
      if (/[?@\d]/.test(t) || !v || v.length > 60 || v.split(/\s+/).length > 4) return "";
      return /^(hi|hello|hey|no|nope|yes|ok|okay|sure|skip|later|none|nothing|thanks?|why|what|how|who|when|where|which|a|an|the)$|\b(i|we|you|my|our|need|want|looking|interested|help|please|price|pricing|cost|website|software|seo|marketing|ads|media|shop|store|business|services?|tell|not|don't|thank)\b/i.test(v) ? "" : v;
    }
    function reachIn(t) { // the email address or phone number in a message
      var m = t.match(/[^\s,;<>()]+@[^\s,;<>()]+\.[a-z]{2,}/i) || t.match(/(?:\+|00)?\d[\d\s().-]{6,18}\d/);
      return m && (/@/.test(m[0]) || m[0].replace(/\D/g, "").length >= 8) ? m[0].trim() : "";
    }
    // the app can't be reached: a short guided conversation, sent like the contact forms
    function local(text, contact) {
      var sl = st.slots, reply, asked = sl.asked || 0; // asked: how many times we've asked their name
      if (contact) { sl.name = sl.name || contact.name; sl.contact = contact.value; }
      else {
        if (!sl.interest && /^(hi+|hello|hey)( (there|dot|team|sir|madam))?[ .,!]*$/i.test(text)) return { reply: "Hello! What would you like help with?" };
        if (!sl.interest) sl.interest = text;
        else if (!sl.name && asked && !sl.contact) sl.name = nameIn(text);
        else if (sl.contact) sl.extra = ((sl.extra || "") + " " + text).trim();
        if (!sl.contact) sl.contact = reachIn(text);
      }
      if (!sl.name && !sl.contact && asked < 2) { sl.asked = asked + 1; reply = asked ? "Noted, I'll pass that on too. And what's your first name?" : "We can help with that. Who am I speaking with? Your first name is enough."; }
      else if (!sl.contact) { reply = (sl.name && !sl.thanked ? "Thanks, " + sl.name.split(" ")[0] + "." : "Noted, I'll pass that on.") + " What's the best email or WhatsApp number for a specialist to reach you?"; sl.thanked = true; }
      else if (!st.lead) {
        var c = sl.contact, d = { name: sl.name || "Chat visitor", email: /@/.test(c) ? c : "", phone: /@/.test(c) ? "" : c, source: "website", campaign: "chat",
          message: "Chat on the website (" + location.pathname + ")\nInterested in: " + (sl.interest || "") + "\n\n" + st.msgs.map(function (m) { return (m.r === "me" ? "Visitor: " : bot + ": ") + m.t; }).join("\n") };
        if (!CFG.preview && CFG.intake) fetch(CFG.intake, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) }).catch(function () {});
        try { if (window.gtag) window.gtag("event", "generate_lead", { form: "chat" }); } catch (e) {}
        return { reply: "Thank you. A specialist will reply within one working day. If you like, you can also request a free audit: " + (LINKS["/free-audit/"] ? location.origin + "/free-audit/" : ""), saved: true };
      } else reply = "Noted. I've added that for the team.";
      return { reply: reply };
    }
    function done(reply, chips, saved, ask) {
      typing(false); addMsg("bot", reply); st.msgs.push({ r: "bot", t: reply });
      if (saved) { var ok = "Your details are with the team. A specialist will reply within one working day."; addMsg("ok", ok); st.msgs.push({ r: "ok", t: ok }); st.lead = true; }
      setChips(chips); keep(); busy = false; sendBtn.disabled = false; footNote();
      if (ask && !st.lead) setTimeout(card, 500);
    }
    function send(text, contact) {
      if (busy) return;
      text = text && text.trim(); if (!text && !contact) return;
      busy = true; sendBtn.disabled = true; setChips([]); panel.classList.add("started");
      var shown = contact ? (contact.name ? contact.name + ", " : "") + contact.value : text;
      addMsg("me", shown); st.msgs.push({ r: "me", t: shown }); keep();
      setTimeout(function () { if (busy) typing(true); }, 250);
      var t0 = Date.now(), finish = function (a, b, c, d) { setTimeout(function () { done(a, b, c, d); }, Math.max(0, 650 - (Date.now() - t0))); };
      if (CFG.preview) { finish("This is a preview, so nothing is sent. On the live website I answer questions from what the site says and pass your enquiry to the team.", []); return; }
      if (st.local) { var l = local(text, contact); finish(l.reply, [], l.saved); return; }
      fetch(CH.api, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: st.sid, message: text || "", contact: contact || null, page: location.pathname, tz: tz }) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, status: r.status, j: j }; }); })
        .then(function (x) {
          if (x.status === 429 || x.status === 400) { finish((x.j && x.j.detail) || "Sorry, could you try that again?", st.chips); return; }
          if (!x.ok) throw new Error(x.status);
          st.sid = x.j.session_id || st.sid;
          try { if (x.j.lead_saved && window.gtag) window.gtag("event", "generate_lead", { form: "chat" }); } catch (e) {}
          finish(x.j.reply, x.j.chips, x.j.lead_saved, x.j.ask_contact);
        })
        .catch(function () { st.local = true; var l = local(text, contact); finish(l.reply, [], l.saved); });
    }
    function footNote() { // once we can reach them, no need to ask for a number again
      var f = $(".chat-foot", panel);
      f.innerHTML = st.lead ? 'A specialist will reply within one working day. <a href="' + CH.privacy + '">Privacy</a>'
        : '<button type="button">Leave your number</button> for a call back. <a href="' + CH.privacy + '">Privacy</a>';
      var cc = $("button", f); if (cc) cc.addEventListener("click", card);
    }
    function fill() {
      log.innerHTML = '<div class="chat-hello"><h3>Hello, I\'m ' + esc(bot) + "</h3><p>" + esc(greet) + '</p><div class="starters">' +
        STARTERS.map(function (s) { return '<button type="button" data-q="' + esc(s[1]) + '">' + esc(s[0]) + GO + "</button>"; }).join("") +
        (LINKS["/solutions/"] ? '<a href="' + LINKS["/solutions/"][1] + '">See the solutions we build' + GO + "</a>" : "") + "</div></div>";
      $$("button[data-q]", log).forEach(function (b) { b.addEventListener("click", function () { send(b.getAttribute("data-q")); }); });
      panel.classList.toggle("started", st.msgs.length > 0);
      st.msgs.forEach(function (m) { addMsg(m.r === "me" ? "me" : m.r === "ok" ? "ok" : "bot", m.t); });
      setChips(st.msgs.length ? st.chips : []); footNote();
    }
    function build() {
      panel = document.createElement("div"); panel.className = "chat"; panel.id = "chat"; panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Chat with " + bot);
      panel.innerHTML = '<div class="chat-top">' + FACE + '<div class="chat-id"><b>' + esc(bot) + "</b><small>AI assistant of dotindot</small></div>" +
        '<button class="chat-icon chat-new" type="button" aria-label="Start a new conversation" title="New conversation">' + RESET + '</button><button class="chat-icon chat-x" type="button" aria-label="Close chat">' + CLOSE + "</button></div>" +
        '<div class="chat-log" aria-live="polite" tabindex="0" aria-label="Conversation"></div><div class="chips"></div>' +
        '<form class="chat-form" novalidate><label class="sr" for="chat-in">Message</label><textarea id="chat-in" rows="1" maxlength="1000" placeholder="Write your question"></textarea><button class="chat-send" type="submit" aria-label="Send">' + SEND + "</button></form>" +
        '<p class="chat-foot"></p>';
      document.body.appendChild(panel);
      log = $(".chat-log", panel); chipBox = $(".chips", panel); ta = $("textarea", panel); sendBtn = $(".chat-send", panel);
      $(".chat-x", panel).addEventListener("click", closeChat);
      $(".chat-new", panel).addEventListener("click", function () { st = st0(); st.open = true; keep(); fill(); ta.focus({ preventScroll: true }); });
      var submit = function () { var v = ta.value; ta.value = ""; ta.style.height = ""; send(v); };
      $(".chat-form", panel).addEventListener("submit", function (e) { e.preventDefault(); submit(); });
      ta.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } });
      ta.addEventListener("input", function () { ta.style.height = "auto"; ta.style.height = Math.min(120, ta.scrollHeight + 2) + "px"; });
      panel.addEventListener("keydown", function (e) { if (e.key === "Escape") closeChat(); });
      fill();
    }
    function openChat(q) {
      if (!panel) build();
      fab.classList.add("open"); fab.setAttribute("aria-expanded", "true"); panel.classList.add("open"); st.open = true; keep();
      if (innerWidth <= 560) root.style.overflow = "hidden";
      log.scrollTop = st.msgs.length ? log.scrollHeight : 0;
      if (q) send(q); else if (fine) ta.focus({ preventScroll: true }); else $(".chat-x", panel).focus({ preventScroll: true });
      try { if (window.gtag) window.gtag("event", "chat_open"); } catch (e) {}
    }
    function closeChat() { panel.classList.remove("open"); fab.classList.remove("open"); fab.setAttribute("aria-expanded", "false"); root.style.overflow = ""; st.open = false; keep(); fab.focus({ preventScroll: true }); }
    function mountChat() {
      if (fab) return;
      fab = document.createElement("button"); fab.type = "button"; fab.className = "dot-fab"; fab.setAttribute("aria-label", "Ask " + bot + ", our assistant"); fab.setAttribute("aria-expanded", "false"); fab.setAttribute("aria-controls", "chat");
      fab.innerHTML = FACE + "<span>Ask " + esc(bot) + "</span>";
      document.body.appendChild(fab); fab.addEventListener("click", function () { openChat(); });
      // on the home page it waits until the first screen has been read; on phones it steps aside at a form
      var hero = $(".hero"), forms = $$("form[data-lead]:not([data-mini]), form[data-apply]"), over = 0, place = function () { fab.classList.toggle("away", (!!hero && scrollY < 260) || (innerWidth < 900 && over > 0)); };
      if ("IntersectionObserver" in window) { var io = new IntersectionObserver(function (es) { es.forEach(function (en) { if (en.isIntersecting) over++; else if (en.target.__on) over--; en.target.__on = en.isIntersecting; }); place(); }, { rootMargin: "-10% 0px -10% 0px" }); forms.forEach(function (f) { io.observe(f); }); }
      addEventListener("scroll", place, { passive: true }); addEventListener("resize", place); place();
      requestAnimationFrame(function () { fab.classList.add("in"); });
      if (st.open && Date.now() - st.at < 6e5 && innerWidth > 560) openChat();
    }
    // every link or button marked data-chat opens the assistant (with an optional first question)
    document.addEventListener("click", function (e) {
      var t = e.target.closest && e.target.closest("[data-chat]"); if (!t) return;
      e.preventDefault(); mountChat(); openChat(t.getAttribute("data-chat") || "");
    });
    var startChat = function () { setTimeout(mountChat, 500); }; // after the page has loaded, so it never competes with the first paint
    if (document.readyState === "complete") startChat(); else addEventListener("load", startChat);
  }

  /* ---------------- UTM memory (first touch wins) ---------------- */
  var src = {};
  try {
    var qs = new URLSearchParams(location.search), keys = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "fbclid", "li_fat_id"];
    src = JSON.parse(localStorage.getItem("dd_src") || "null");
    if (!src) {
      src = { landing: location.pathname, referrer: document.referrer || "", at: new Date().toISOString() };
      keys.forEach(function (k) { if (qs.get(k)) src[k] = qs.get(k); });
      localStorage.setItem("dd_src", JSON.stringify(src));
    }
  } catch (e) { src = src || {}; }

  /* ---------------- lead forms → CRM ---------------- */
  function sourceOf(s) {
    var m = (s.utm_medium || "").toLowerCase(), so = (s.utm_source || "").toLowerCase(), ref = (s.referrer || "").toLowerCase();
    if (s.gclid || /cpc|ppc|paid/.test(m)) return "ads";
    if (s.fbclid || /facebook|instagram|meta/.test(so)) return m ? "ads" : "website";
    if (s.li_fat_id || /linkedin/.test(so) || /linkedin/.test(ref)) return "linkedin";
    if (m === "referral" || so === "referral") return "referral";
    return "website";
  }
  var KNOWN = { name: 1, email: 1, phone: 1, company: 1, interest: 1, budget: 1, message: 1, website: 1, contact: 1, website_url_hp: 1 };
  document.addEventListener("submit", function (ev) {
    var form = ev.target.closest && ev.target.closest("form[data-lead]"); if (!form) return;
    ev.preventDefault();
    var status = $(".status", form), btn = $('button[type="submit"]', form);
    var hp = form.querySelector('[name="website_url_hp"]'); if (hp && hp.value) return;
    var fd = new FormData(form), d = {}; fd.forEach(function (v, k) { d[k] = String(v).trim(); });
    var miniForm = form.hasAttribute("data-mini");
    var err = function (msg, field) { status.textContent = msg; status.className = "status err"; if (field) field.focus(); };
    if (miniForm) {
      var c = d.contact || "";
      if (/@/.test(c)) d.email = c; else d.phone = c;
      d.name = d.name || ("Visitor " + c + (form.getAttribute("data-lead") ? " (" + form.getAttribute("data-lead").replace(/-/g, " ") + ")" : ""));
      if (!c || (d.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(d.email)) || (d.phone && c.replace(/\D/g, "").length < 7)) return err("Please enter a valid email address.", form.elements.contact);
    } else {
      if (!d.name) return err("Please add your name.", form.elements.name);
      if (!(d.phone || d.email)) return err("Please add an email address or phone number so we can reply.", form.elements.email);
      if (d.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(d.email)) return err("Please check the email address.", form.elements.email);
    }
    var extras = Object.keys(d).filter(function (k) { return !KNOWN[k] && d[k]; }).map(function (k) { return k[0].toUpperCase() + k.slice(1) + ": " + d[k]; });
    var notes = [
      d.interest ? "Interested in: " + d.interest : "", d.budget ? "Budget: " + d.budget + " (" + CUR + ")" : "", d.message || "",
      d.website ? "Website: " + d.website : "", d.company ? "Company: " + d.company : ""].concat(extras, ["Time zone: " + tz,
      "Page: " + location.href, src.landing ? "Landed on: " + src.landing : "", src.referrer ? "Referrer: " + src.referrer : "",
      src.utm_source ? "UTM: " + [src.utm_source, src.utm_medium, src.utm_campaign].filter(Boolean).join(" / ") : ""]).filter(Boolean);
    var payload = { name: d.name, phone: d.phone || "", email: d.email || "", company: d.company || "", source: sourceOf(src), campaign: src.utm_campaign || form.getAttribute("data-lead") || "website", value: "", message: notes.join("\n") };
    btn.disabled = true; status.textContent = "Sending…"; status.className = "status";
    var done = function () {
      status.textContent = miniForm ? "Thank you. We'll be in touch shortly." : "Thank you. A specialist will reply within one working day."; status.className = "status ok";
      form.reset(); btn.disabled = false;
      try { if (window.gtag) window.gtag("event", "generate_lead", { form: form.getAttribute("data-lead") }); } catch (e) {}
      var next = form.getAttribute("data-next"); if (next) setTimeout(function () { location.href = next; }, 900);
    };
    var fail = function () {
      btn.disabled = false; status.className = "status err";
      var waUrl = "https://wa.me/" + CFG.whatsapp + "?text=" + encodeURIComponent("Hello Dotindot, I'm " + d.name + (d.company ? " from " + d.company : "") + ". " + (d.message || "I'd like to talk about " + (d.interest || "growing our business") + "."));
      status.innerHTML = "We couldn't send that just now. <a href=\"" + waUrl + "\" target=\"_blank\" rel=\"noopener\">Send it on WhatsApp</a> or email <a href=\"mailto:" + CFG.email + "\">" + CFG.email + "</a>.";
    };
    if (CFG.preview) { setTimeout(function () { done(); status.textContent = "This is a preview, so nothing was sent."; }, 500); return; }
    var url = CFG.intake || "";
    if (!url || url.indexOf("PASTE_YOUR") > -1) return fail();
    fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (r) { r.ok ? done() : fail(); }).catch(fail);
  });
})();

// ---------- careers: apply with a CV (posts to the app's /api/careers/apply; works without JavaScript too) ----------
(function () {
  var forms = document.querySelectorAll("form[data-apply]"); if (!forms.length) return;
  var CFG = window.__DD || {}, MAX = 5 * 1024 * 1024, OK = /\.(pdf|docx?)$/i;
  var kb = function (n) { return n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; };
  Array.prototype.forEach.call(forms, function (form) {
    var drop = form.querySelector(".drop"), file = form.querySelector('input[type="file"]'), label = drop && drop.querySelector(".drop-t");
    var status = form.querySelector(".status"), btn = form.querySelector('button[type="submit"]');
    var say = function (msg, ok) { status.textContent = msg; status.className = "status " + (ok ? "ok" : "err"); };
    var show = function () {
      var f = file.files && file.files[0];
      drop.classList.toggle("has", !!f);
      label.innerHTML = f ? "<b></b><small></small>" : "<b>Attach your CV</b><small>PDF or Word, up to 5 MB</small>";
      if (f) { label.querySelector("b").textContent = f.name; label.querySelector("small").textContent = kb(f.size) + ", tap to change"; }
    };
    if (file) {
      file.addEventListener("change", function () { show(); var f = file.files[0]; if (f && (!OK.test(f.name) || f.size > MAX)) say(f.size > MAX ? "That file is larger than 5 MB." : "Please attach a PDF or Word file.", false); else status.textContent = ""; });
      ["dragenter", "dragover"].forEach(function (t) { drop.addEventListener(t, function () { drop.classList.add("over"); }); });
      ["dragleave", "drop"].forEach(function (t) { drop.addEventListener(t, function () { drop.classList.remove("over"); }); });
    }
    form.addEventListener("submit", function (ev) {
      if (!window.fetch || !window.FormData) return;  // the browser posts the form itself
      ev.preventDefault();
      var el = form.elements, f = file && file.files[0];
      if (el.website_url && el.website_url.value) return;
      if (el.page) el.page.value = location.pathname;
      if (!el.name.value.trim()) { say("Please add your name.", false); return el.name.focus(); }
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(el.email.value.trim())) { say("Please check your email address.", false); return el.email.focus(); }
      if (el.phone.value.replace(/\D/g, "").length < 8) { say("Please add a phone number with its country code.", false); return el.phone.focus(); }
      if (!f) { say("Please attach your CV (PDF or Word).", false); return file.focus(); }
      if (!OK.test(f.name)) { say("Please attach your CV as a PDF or Word file.", false); return file.focus(); }
      if (f.size > MAX) { say("Your CV is larger than 5 MB. Please attach a smaller file.", false); return file.focus(); }
      if (!el.consent.checked) { say("Please tick the box so we can keep your application.", false); return el.consent.focus(); }
      btn.disabled = true; say("Sending…", true); status.className = "status";
      var done = function () {
        var name = el.name.value.trim().split(" ")[0];
        form.innerHTML = '<div class="full applied" role="status"><p class="lead"></p><p class="fine">If your experience fits, we\'ll be in touch by email or phone. Meanwhile, see <a class="link" href="/insights/">how we think</a>.</p></div>';
        form.querySelector(".lead").textContent = "Thank you, " + name + ". Your application is in.";
        var top = form.getBoundingClientRect().top; if (top < 80 || top > innerHeight - 160) window.scrollTo({ top: scrollY + top - innerHeight / 3, behavior: "smooth" });
        try { if (window.gtag) window.gtag("event", "job_application", { job: location.pathname }); } catch (e) {}
      };
      if (CFG.preview) { setTimeout(function () { btn.disabled = false; say("This is a preview, so nothing was sent.", true); }, 500); return; }
      fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { if (r.ok) done(); else { btn.disabled = false; say(typeof d.detail === "string" ? d.detail : "Something went wrong. Please try again.", false); } }); })
        .catch(function () { btn.disabled = false; say("We couldn't send that just now. Please check your connection, or email your CV to " + (CFG.email || "us") + ".", false); });
    });
  });
})();
