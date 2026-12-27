// Example screens: what each solution looks like, drawn in HTML with sample data. No pictures of any client's system, no names and no logos.
// They are sharp at every width and stay readable on a phone, where the less important columns step back (screens.css). Every figure adds up.
const bar = (n) => `<i class="u-bar"><i style="width:${n}%"></i></i>`;
const st = (tone, text) => `<span class="u-st ${tone}">${text}</span>`;
const top = (title, right = "") => `<div class="u-top"><b>${title}</b>${right ? `<span>${right}</span>` : ""}</div>`;
const h = (t) => `<p class="u-h">${t}</p>`;
const row = (a, b, cls = "") => `<div class="u-row ${cls}"><span>${a}</span><span>${b}</span></div>`;
const table = (cls, heads, rows, cols) => `<div class="u-tab ${cls}" style="--c:${cols}"><div class="u-tr th">${heads.map(([t, c = ""]) => `<span class="${c}">${t}</span>`).join("")}</div>${rows.map((r) => `<div class="u-tr">${r.map((t, i) => `<span class="${heads[i][1] || ""}">${t}</span>`).join("")}</div>`).join("")}</div>`;
const figs = (list) => `<div class="u-figs">${list.map(([a, b]) => `<div><b>${a}</b><span>${b}</span></div>`).join("")}</div>`;
const legend = (...list) => `<p class="u-legend">${list.map(([c, t]) => `<span><i class="${c}"></i>${t}</span>`).join("")}</p>`;
const slide = (n) => `<i class="u-slide" style="--at:${n}%"></i>`;
const keys = (...list) => `<span class="u-keys">${list.map((t, i) => `<i class="${i ? "" : "on"}">${t}</i>`).join("")}</span>`;

// ---------- one for each solution ----------
const talks = [["Meenakshi, textile mill", "9:00", "I would like to speak to somebody about the second order", st("act", "Needs a person")], ["Priya, boutique", "10:46", "Assistant: Noted, an online store with payment.", ""],
  ["Varun, workshop", "10:38", "Assistant: ₹35,400 is open, due on 28 January.", ""], ["Kavitha", "10:10", "Assistant: The visit is planned for Tuesday, 11 am.", ""], ["Joseph", "9:32", "Voice message, 14 seconds. Answered.", ""]];
const inbox = `${top("Inbox", "5 conversations today")}
<div class="u-cols inbox"><div class="u-list">${talks.map(([who, when, said, flag], i) => `<div class="u-talk${i === 1 ? " on" : ""}"><p><b>${who}</b><span>${when}</span></p><p class="said">${said}</p>${flag ? `<p>${flag}</p>` : ""}</div>`).join("")}</div>
<div class="u-chat"><p class="u-h">Priya, boutique. New enquiry</p><p class="in">Hi, I saw your ad. Can customers order and pay online?</p><p class="out"><small>Assistant</small>Hello! Yes: with UPI and cards, and the order goes straight to your stock. How many products would you like to show?</p><p class="in">About 60</p>
<p class="out"><small>Assistant</small>Noted: an online store with about 60 products. A specialist will write to you here today.</p><p class="ev">Saved as a lead, from the advertisement “New arrivals”</p><p class="write">Write a message. The assistant goes quiet.</p></div></div>`;

const access = `${top("AI access", "3 assistants connected")}
<div class="u-cols"><div>${h("Who may do what")}${[["Claude, for the owner", "Works as Owner. Sales, stock and accounts.", "Read only"], ["ChatGPT, for the sales team", "Works as Sales. Leads and quotations.", "Reads and prepares"], ["Monthly report", "Works as Accounts. Ends on 31 March.", "Read only"]].map(([a, b, c]) => `<div class="u-who"><p><b>${a}</b><span>${b}</span></p>${st("ok", c)}</div>`).join("")}
<div class="opt"><p class="u-h" style="margin-top:1.6em">House rules</p><p>Never write to a customer. Prepare a draft and ask.</p><p>Amounts are in Indian rupees.</p></div></div>
<div class="u-chat">${h("A question")}<p class="in">Which customers have owed us more than ₹1 lakh for over 60 days?</p><p class="out"><small>Claude</small>Two, together ₹3,63,000:<br>Textile mill, Erode: ₹2,45,000, 74 days<br>Builder, Salem: ₹1,18,000, 66 days<br>Shall I prepare the reminders?</p><p class="in">Yes</p>
<div class="u-ask"><p><b>2 payment reminders by WhatsApp</b><span>Waiting for your approval</span></p>${keys("Approve", "Decline")}</div><p class="ev opt">10:42 read open bills. 10:43 prepared 2 reminders</p></div></div>`;

const stage = (list, at) => `<ol class="u-line">${list.map((t, i) => `<li class="${i < at ? "done" : i === at ? "now" : ""}"><i></i><span>${t}</span></li>`).join("")}</ol>`;
const contractor = `${top("1000 kVA substation, spinning mill", "Planned finish: 30 January")}
${stage(["Enquiry", "Survey", "Estimate", "Project", "Billing", "Service"], 3)}
<div class="u-cols"><div>${h("Progress at the site")}${[["Foundation and civil work", 100], ["Transformer and panels", 80], ["Cabling", 45], ["Testing", 0]].map(([t, n]) => `<div class="u-prog"><span>${t}</span>${bar(n)}<b>${n} %</b></div>`).join("")}</div>
<div>${h("Waiting for a decision")}${row("<b>Two more earth pits</b><br>Client, with a one-time code", "₹60,600")}${row("<b>Drawing SLD 02, revision 1</b><br>Consultant", "Open it")}${row("<b>240 m of cable</b><br>Director", "₹4,38,000")}</div></div>
${figs([["₹42.5 L", "Order value"], ["₹27.2 L", "Billed"], ["₹21.8 L", "Received"], ["₹5.4 L", "To collect"]])}`;

const board = [["Survey", ["5 kW, home, Erode", "12 kW, school, Karur"]], ["Design", ["50 kW, factory, Salem"]], ["Procurement", ["3 kW, home, Gobi", "8 kW, clinic, Erode"]], ["Installation", ["5 kW, home, Erode", "25 kW, mill, Tiruppur"]], ["Approvals", ["3 kW, home, Bhavani", "10 kW, shop, Erode"]], ["Switch-on", ["5 kW, home, Namakkal"]]];
const solar = `${top("Installations", "10 in progress, 126 kW")}
<div class="u-board">${board.map(([t, list]) => `<div><p><b>${t}</b><span>${list.length}</span></p>${list.map((x) => `<p class="c${t === "Installation" && x.startsWith("5 kW") ? " on" : ""}">${x}</p>`).join("")}</div>`).join("")}</div>
<div class="u-cols"><div>${h("5 kW, home, Erode: checklist for the installation")}${[["Structure fixed and earthed", 1], ["10 of 10 panel serial numbers recorded", 1], ["Inverter serial number recorded", 1], ["Insulation test", 0], ["Photos for the net meter application", 0]].map(([t, ok]) => `<p class="u-ck${ok ? " ok" : ""}">${t}</p>`).join("")}</div>
<div>${h("Next dates")}${row("<b>Inspection</b><br>3 kW, Bhavani", "Tue 12 Jan")}${row("<b>Net meter</b><br>10 kW, Erode", "Thu 14 Jan")}${row("<b>Handover</b><br>5 kW, Namakkal", "Fri 15 Jan", "opt")}</div></div>`;

const retail = `${top("Orders today", "Counter, dealers and marketplaces")}
${table("orders", [["Order"], ["From"], ["Item"], ["Branch"], ["Amount", "r"], ["Status"]],
  [["2041", "Counter", "Table fan, 2 pieces", "Erode", "₹3,900", st("ok", "Paid by UPI")], ["2042", "Dealer", "1.5 HP pump, 25 pieces", "Erode", "₹2,11,250", st("act", "Over the limit")], ["2043", "Amazon", "LED panel, 1 piece", "Salem", "₹640", st("ok", "Packed")],
    ["2044", "Flipkart", "Extension board, 3 pieces", "Erode", "₹1,470", st("", "To pack")], ["2045", "Counter", "Motor, serial number read", "Coimbatore", "₹12,800", st("ok", "Paid by card")]], "4.2em 6.4em minmax(0,1fr) 7em 6.4em 9.4em")}
<div class="u-cols"><div>${h("1.5 HP pump: stock by branch")}${[["Erode", 62], ["Coimbatore", 38], ["Salem", 14]].map(([t, n]) => `<div class="u-prog"><span>${t}</span>${bar(n * 1.5)}<b>${n}</b></div>`).join("")}</div>
<div>${h("To look at")}${row("<b>Salem is below the minimum</b><br>Move 20 from Erode", "Prepare")}${row("<b>Dealer has ₹1,84,000 open</b><br>Limit ₹2,00,000", "Decide")}</div></div>`;

const pin = (x, y, on = "") => `<g transform="translate(${x} ${y})"><path d="M0 0c-9-11-14-17-14-25a14 14 0 1 1 28 0c0 8-5 14-14 25z" fill="${on ? "#fe7b1b" : "#10203a"}"/><circle cy="-25" r="5" fill="#fff"/></g>`;
const map = `<svg class="u-map" viewBox="0 0 420 330" preserveAspectRatio="xMidYMid slice"><path fill="#eef2f7" d="M0 0h420v330H0z"/><path d="M-10 250c90-30 120 20 210 0s130-70 230-50v140H-10z" fill="#dce9f3"/><path d="M250 24h92v74h-92zM36 150h84v56H36z" fill="#e0ebdf"/>
<g fill="none" stroke="#fff"><path stroke-width="13" d="M-10 118c110 4 160-22 440-14M172-10c-6 120 26 160 14 360"/><path stroke-width="7" d="M-10 44h182M172 60h258M60-10v240M320 104v110M186 176h250M100 118v100"/></g>${pin(96, 100)}${pin(232, 90, 1)}${pin(330, 168)}${pin(150, 226)}</svg>`;
const property = `${top("Properties", "4 on the website, 1 to check")}
<div class="u-cols"><div>${table("places", [["Property"], ["Price", "r"], ["Status"]],
  [["<b>House with garden, 3 bedrooms</b><br>Thindal, Erode", "₹85 L", st("ok", "On the website")], ["<b>Office floor, 2,400 sq ft</b><br>Brough Road, Erode", "₹65,000 a month", st("ok", "On the website")], ["<b>Warehouse with loading dock</b><br>Chithode", "₹95,000 a month", st("ok", "On the website")],
    ["<b>Flat for short stays</b><br>Mettur Road", "₹3,200 a night", st("ok", "On the website")], ["<b>Farm land, 2.5 acres</b><br>Kanjikoil", "₹45 L", st("act", "Papers to check")]], "minmax(0,1fr) 8.6em 9em")}</div>
<div class="opt">${map}<div class="u-note"><b>Office floor, 2,400 sq ft</b><span>3 enquiries this week. Next visit: Wednesday, 4 pm</span></div></div></div>`;

const firms = [["Power", "ggggygg gggggg"], ["Water", "gggyggg gggygg"], ["Property", "ggggggg gggggg"], ["Trade", "gyggggr ggyggg"], ["Finance", "ggggggg gggggb"], ["Recycling", "ggrgggg gygggb"], ["Solar", "ggggggy gggggg"]];
const group = `${top("Tuesday evening, all companies", "Reports: 5 of 7 sent")}
<div class="u-cols"><div>${h("Daily reports, last 13 working days")}<div class="u-heat">${firms.map(([t, days]) => `<div><span>${t}</span>${[...days].map((d) => `<i class="${d === " " ? "gap" : d}"></i>`).join("")}</div>`).join("")}</div>${legend(["g", "Sent"], ["y", "Late"], ["r", "Missing"], ["b", "Due by 8 pm"])}</div>
<div>${h("Cash and bank, next seven days")}${row("Today", "<b>₹5.32 Cr</b>")}${row("Expected", "₹0.36 Cr")}${row("Payments due", "− ₹0.93 Cr")}${row("<b>In seven days</b>", "<b>₹4.75 Cr</b>", "sum")}</div></div>
<div class="u-cols"><div>${h("Help needed")}${row("<b>Power:</b> the inspection moved to next week", "Answer")}${row("<b>Trade:</b> approval for an extra crew", "Decide")}</div><div class="opt">${h("Tasks")}${row("Overdue", "<b>4</b>")}${row("Due this week", "<b>11</b>")}</div></div>`;

const goods = {
  lamp: '<path d="M60 8v34" stroke="#10203a" stroke-width="2.5"/><path d="M24 84c0-24 16-40 36-40s36 16 36 40z" fill="#c9974a"/><path d="M24 84h72v5H24z" fill="#a97a34"/><circle cx="60" cy="93" r="7" fill="#ffe3b3"/>',
  planter: '<g fill="#5f8a63"><path d="M60 66C52 40 34 34 24 36c2 18 16 30 36 30z"/><path d="M60 66c6-28 22-38 36-36-2 20-16 34-36 36z" fill="#7ba47c"/><path d="M60 66c-6-22-4-42 2-52 9 12 8 34-2 52z" fill="#4d7652"/></g><path d="M34 66h52l-7 44H41z" fill="#c8693d"/><path d="M31 62h58v10H31z" fill="#b45a31"/>',
  kettle: '<path d="M38 40c4-18 40-18 44 0" fill="none" stroke="#10203a" stroke-width="6" stroke-linecap="round"/><path d="M84 66l22-16 4 6-20 24z" fill="#8fa3bd"/><path d="M30 104c-6-30 6-56 30-56s36 26 30 56z" fill="#a9bad0"/><path d="M28 102h64v7H28z" fill="#8fa3bd"/><circle cx="60" cy="45" r="5" fill="#10203a"/>',
  vase: '<path d="M50 14h20v16c0 10 22 20 22 46 0 20-12 34-32 34S28 96 28 76c0-26 22-36 22-46z" fill="#dfe6ef"/><path d="M29 70c10 5 52 5 62 0 1 5 1 10 0 14-10 5-52 5-62 0-1-4-1-9 0-14z" fill="#fe7b1b"/><path d="M47 10h26v7H47z" fill="#c5d0de"/>',
};
const good = (k, name, price, tone) => `<div class="u-good"><div style="background:${tone}"><svg viewBox="0 0 120 120">${goods[k]}</svg></div><p><b>${name}</b><span>${price}</span></p></div>`;
const store = `${top("Lamps, pots and kitchenware", "Search, account and basket")}
<div class="u-cols shop"><div class="u-goods">${good("lamp", "Brass pendant lamp", "₹1,850", "#f7f0e6")}${good("planter", "Terracotta planter", "₹640", "#eef3ee")}${good("kettle", "Steel kettle, 1.5 l", "₹1,290", "#eef2f7")}${good("vase", "Glazed vase", "₹980", "#fdf0e6")}</div>
<div>${h("Your basket")}${row("Brass pendant lamp", "₹1,850")}${row("Terracotta planter", "₹640")}${row("<b>Total with GST</b>", "<b>₹2,490</b>", "sum")}<p class="u-pick on"><b>Home delivery</b><span>Arrives on Thursday</span></p><p class="u-pick"><b>Pick up in Erode</b><span>Ready today from 4 pm</span></p><p class="u-pay">Pay ₹2,490 by UPI</p></div></div>`;

const calc = `${top("What would solar save you?", "Result while you type")}
<div class="u-cols calc"><div>${h("Your figures")}<p class="u-f"><span>Last electricity bill, two months</span><b>₹8,400</b></p>${slide(42)}<p class="u-f"><span>Building</span>${keys("Home", "Shop", "Factory")}</p><p class="u-f"><span>Free roof area</span><b>600 sq ft</b></p>${slide(60)}<p class="u-pay">Send me this result</p></div>
<div>${h("Your result")}<p class="u-big"><b>5 kW</b><span>10 panels on about 500 sq ft</span></p><div class="u-two"><div><span>Bill for a year today</span><i style="width:100%"></i><b>₹50,400</b></div><div class="new"><span>With solar</span><i style="width:5%"></i><b>₹2,400</b></div></div>${row("Saved every year", "<b>₹48,000</b>")}${row("Price after the subsidy", "<b>₹1,97,000</b>")}${row("Paid back after", "<b>about 4 years</b>")}</div></div>`;

const login = `${top("Good morning, Meera", "Your project: solar system, 5 kW")}
${stage(["Survey", "Design", "Material", "Installation", "Approvals", "Switch-on"], 3)}
<div class="u-cols"><div>${h("Waiting for your answer")}<div class="u-ask"><p><b>Second earth pit, ₹12,400</b><span>The soil test asks for it. The drawing is attached.</span></p>${keys("Approve", "Ask")}</div>${h("Bills")}${row("<b>Second payment</b><br>Due on 15 January", "₹98,500 &nbsp;<b class='go'>Pay</b>")}${row("<b>First payment</b><br>Received on 18 December", "₹98,500", "opt")}</div>
<div class="u-chat">${h("Ask the assistant")}<p class="in">When will the meter be installed?</p><p class="out"><small>Assistant</small>The inspection is booked for 21 January. The net meter usually follows within two weeks after it. I will tell you here when the date is fixed.</p><p class="write">Ask in English, தமிழ், हिन्दी …</p></div></div>`;

// ---------- for the services ----------
const summary = `${top("Good morning. This was Monday", "Sent at 8:00 to your phone")}
<div class="u-eight">${[["₹2,45,000", "received, 3 payments", ""], ["₹63,880", "overdue, 1 bill", "act"], ["6", "new enquiries", ""], ["4", "follow-ups due today", ""], ["2", "quotations without an answer", ""], ["3", "approvals waiting for you", "act"], ["11 of 12", "people at work", ""], ["1", "project behind its date", "act"]].map(([a, b, c]) => `<div class="${c}"><b>${a}</b><span>${b}</span></div>`).join("")}</div>
<div class="u-cols"><div>${h("Done overnight, by itself")}<p class="u-ck ok">2 friendly reminders for open quotations</p><p class="u-ck ok">Payment link sent for the overdue bill</p><p class="u-ck ok">4 supplier invoices read and entered</p></div><div>${h("Needs you")}${row("Invoice 4711: price differs from the order", "Look")}${row("Leave for two people next week", "Decide")}</div></div>`;

const chips = { r: "Reel", p: "Post", s: "Story", a: "Ad" };
const month = [[["r", "new arrivals"], ["s", "price list"], ["p", "size guide"], ["r", "how it is made"], ["a", "festive offer"]], [["p", "new colours"], ["r", "styling tips"], ["s", "offer"], ["a", "website visit"], ["r", "saree care"]], [["r", "lookbook"], ["s", "reviews"], ["p", "gift ideas"], ["a", "festive offer"], ["r", "new year"]]];
const cal = (weeks, first) => `<div class="u-cal"><div class="th">${["Mon", "Tue", "Wed", "Thu", "Fri"].map((d) => `<span>${d}</span>`).join("")}</div>${weeks.map((w, i) => `<div>${w.map(([k, t], j) => `<div><span>${first + i * 7 + j}</span><p class="${k}"><b>${chips[k]}</b> ${t}</p></div>`).join("")}</div>`).join("")}</div>`;
const calendar = `${top("January, all channels", "15 planned, 9 approved")}${cal(month, 4)}${legend(["cr", "Reel"], ["cp", "Post"], ["cs", "Story"], ["ca", "Advertisement"])}`;

// ---------- small ones for the line on the home page ----------
const miniCal = `<div class="m-cal"><div class="th"><span>Wed</span><span>Thu</span><span>Fri</span></div>${[[6, "r", "arrivals"], [7, "s", "prices"], [8, "p", "sizes"], [13, "p", "colours"], [14, "r", "styling"], [15, "a", "offer"]].map(([d, k, t]) => `<div><span>${d}</span><p class="${k}"><b>${chips[k]}</b>${t}</p></div>`).join("")}</div>`;
const miniShop = `<div class="m-shop"><p class="m-top"><b>New arrivals</b><span>Basket (1)</span></p><div>${good("lamp", "Brass lamp", "₹1,850", "#f7f0e6")}${good("planter", "Planter", "₹640", "#eef3ee")}</div><p class="u-pay">Order now</p></div>`;
const miniChat = `<div class="m-chat u-chat"><p class="in">Is the brass lamp available for Friday?</p><p class="out"><small>Assistant</small>Yes, two are in stock. Order by 4 pm today and it arrives on Thursday. Shall I send the link?</p><p class="in">Yes please</p></div>`;
const miniBill = `<div class="m-bill"><p class="m-top"><b>Invoice 1042</b>${st("ok", "Paid")}</p>${row("Brass pendant lamp", "₹1,567.80")}${row("CGST 9 %", "₹141.10")}${row("SGST 9 %", "₹141.10")}${row("<b>Total</b>", "<b>₹1,850.00</b>", "sum")}<p class="m-foot">Stock and accounts are updated</p></div>`;

export const screens = {
  "whatsapp-assistant": ["An inbox with five conversations. The assistant has answered four, one customer wants to speak to a person. On the right the assistant takes an enquiry for an online store", inbox],
  "ai-access": ["Three AI assistants with their rights. On the right the owner asks for old open bills, and two payment reminders wait for approval", access],
  "contractor-erp": ["A substation project with its steps from enquiry to service, the progress at the site, three decisions that are waiting, and what is billed and received", contractor],
  "solar-business-software": ["Ten solar installations in six stages, the checklist of one of them and the next dates", solar],
  "retail-wholesale-erp": ["Orders from the counter, a dealer, Amazon and Flipkart in one list, and the stock of a pump in three branches", retail],
  "property-management-software": ["A list of five properties with price and status, and a map with their places", property],
  "group-management-system": ["Daily reports of seven companies over two weeks, the cash position for the next seven days, and where help is needed", group],
  "online-stores": ["An online store with a lamp, a planter, a kettle and a vase, and a basket with home delivery or pick-up", store],
  "website-calculators": ["A savings calculator: from the electricity bill to the size of the system, the saving and the time until it is paid back", calc],
  "customer-logins": ["A customer's login with the steps of the project, extra work to approve, a bill to pay and an assistant", login],
  summary: ["A summary of the day before: money received, overdue bills, new enquiries, follow-ups, approvals, and what was done overnight", summary],
  calendar: ["Three weeks of a content calendar with reels, posts, stories and advertisements", calendar],
};
export const minis = { marketing: miniCal, commerce: miniShop, automation: miniChat, software: miniBill };
