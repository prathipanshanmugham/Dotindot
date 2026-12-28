import { readFileSync } from "node:fs";
// All copy for dotindot.in. Plain, professional, specific: short sentences, no slogans, nothing we can't back up.
// Solutions, testimonials, team, offices, certifications and key numbers are edited in the app (Website editor) and start
// from site.config.json and solutions.json. Two rules for every text: no client is named, and nothing is said about the systems we run ourselves.

export const stages = [
  { key: "marketing", name: "Marketing & content", brief: "Marketing", moment: "Customers find you",
    about: "Advertising, social media, search, creators, design and video, planned as one campaign and measured in enquiries.",
    scene: "camera", photo: "studio", record: ["Reel, Friday 6 pm", "Approved", "The new brass lamp, 20 seconds"] },
  { key: "commerce", name: "E-commerce & websites", brief: "Websites", moment: "They enquire or buy",
    about: "Websites and online stores that load fast, explain what you sell and take the enquiry, the order and the payment.",
    scene: "card", photo: "yarn", record: ["Order 318", "Paid", "One brass lamp, ₹1,850"] },
  { key: "automation", name: "AI chatbots & automation", brief: "AI", moment: "Every enquiry is answered",
    about: "Chatbots that answer within seconds on WhatsApp, Instagram and your website, and automation for the follow-ups, documents and reports behind them.",
    scene: "phone", photo: "press", record: { ask: "Where is my lamp?", answer: "It left yesterday and arrives on Thursday. Here is the link." } },
  { key: "software", name: "ERP & business software", brief: "ERP", moment: "The work is done and billed",
    about: "ERP, CRM, portals and dashboards built around the way your company works, up to the paid invoice.",
    scene: "parcel", photo: "workshop", record: ["Invoice 1042", "Sent", "Delivered. Stock and accounts are updated."] },
];
// scene and photo: the photographs of a part (photos.json), at the top of the home page and beside its services. record: the example card on
// the scene, what the system notes at that moment. The four tell one story, from the first post to the invoice.
export const practices = stages.map((x) => [x.key, x.name, x.about]);

const _services = [
  {
    slug: "performance-ads", group: "marketing", name: "Performance Marketing", aka: "online advertising, PPC and paid social", icon: "target",
    short: "Paid advertising on Google, Meta, YouTube and LinkedIn, managed for qualified leads and sales.",
    promise: "Advertising managed against business results: qualified enquiries, sales and what each one costs. Not impressions or clicks.",
    plain: "We plan, build and manage paid campaigns on Google Search and Performance Max, Meta (Facebook and Instagram), YouTube and LinkedIn. The service covers audience and keyword strategy, ad copy and creative, campaign landing pages, conversion tracking and weekly optimisation, with reporting tied to enquiries and revenue.",
    flow: [["Strategy and tracking", "objectives, budgets, audiences and conversion tracking agreed and set up"], ["Launch", "campaigns, creative and landing pages go live"], ["Optimisation", "weekly adjustments and a monthly review against cost per result"]],
    example: "A residential solar installer needs qualified enquiries from homeowners in three districts. We run Google Search campaigns for high-intent searches and Meta lead campaigns with a short qualification form, deliver each enquiry to the sales team immediately, and report cost per qualified lead every week.",
    gets: ["Campaign strategy, budget plan and channel mix", "Ad copy and creative, with new variations tested every month", "Landing pages built for each campaign", "Conversion tracking across forms, calls and WhatsApp", "Real-time lead delivery to your team or CRM", "Weekly optimisation and a monthly report: spend, enquiries, cost per enquiry and sales"],
    needs: ["Clarity on target customers, regions and average order value", "An advertising budget, paid directly to the platforms", "Prompt follow-up of enquiries and feedback on their quality"],
    highlights: ["Google Search and Performance Max", "Meta (Facebook and Instagram) advertising", "YouTube and LinkedIn campaigns", "Conversion tracking and reporting"],
    fit: ["You need a predictable flow of qualified enquiries or online sales", "You advertise but cannot attribute results to your spend", "You are entering a new city, region or country", "You want to scale campaigns that already work"],
    steps: [["Week 1", "Audience research, tracking set-up and campaign plan"], ["Week 2", "Campaigns, creative and landing pages go live"], ["Weeks 3–4", "Budget moved to the best-performing audiences and ads"], ["Monthly", "New creative tests and a performance review"]],
    faq: [["What advertising budget is required?", "Enough for the platforms to learn who buys from you, which usually means about 30 enquiries or sales a month. If a budget is too small to produce reliable results, we say so before any money is spent."],
      ["Do you charge a percentage of ad spend?", "No. Management is a fixed monthly fee agreed in the quotation. Advertising budgets are paid directly to Google, Meta and the other platforms, so you always see where the money went."],
      ["How soon do campaigns go live?", "Usually within seven working days of approval. The first two weeks are a learning period; cost per enquiry normally starts to improve from the fourth week."],
      ["Should we advertise on Google or on Meta?", "Google reaches people actively searching for what you sell; Meta reaches people based on their interests and profile. Many businesses need both. We recommend a starting mix after the audit."]],
    technical: ["Meta, Google, YouTube, LinkedIn and TikTok campaigns", "Pixel and server-side conversion tracking (Conversions API, enhanced conversions)", "Monthly creative testing, scored by cost per qualified lead or sale", "Dedicated campaign landing pages", "Offline conversions imported from your CRM so platforms optimise for real customers"],
  },
  {
    slug: "social-content", group: "marketing", name: "Social Media Management", aka: "social media marketing and content production", icon: "social",
    short: "Strategy, content production, publishing and community management for Instagram, Facebook, LinkedIn and YouTube.",
    promise: "A consistent, professional social media presence that builds trust and generates enquiries, managed end to end.",
    plain: "We define your content strategy, plan a monthly calendar, produce reels, posts and stories, write captions, publish on schedule and manage comments and messages during business hours. Every month we report growth, reach, engagement and enquiries, and adjust the plan accordingly.",
    flow: [["Strategy and calendar", "content pillars and a monthly plan, approved by you"], ["Production and publishing", "reels, posts and stories produced and scheduled"], ["Community and reporting", "comments and messages managed; monthly performance report"]],
    example: "A furniture showroom wants a steady flow of enquiries from Instagram. Each month we film in the showroom, publish reels and carousel posts on a fixed schedule, respond to comments and messages, and pass purchase enquiries to the sales team.",
    gets: ["A content strategy and monthly calendar, approved before publishing", "Reels, carousel posts and stories produced for each platform", "Captions written in your brand's tone of voice", "Scheduling and publishing", "Comment and message management during business hours", "A monthly report: followers, reach, engagement and enquiries"],
    needs: ["A briefing on your brand, products and customers", "Access to your social media accounts", "Time for filming each month, or existing photos and videos"],
    highlights: ["Content strategy and monthly calendar", "Reels, posts and stories", "Community management", "Monthly growth reporting"],
    fit: ["You need a regular presence but lack the time or team", "Customers check your social media before they contact you", "You want founders or leaders to be visible in your industry", "Your current accounts are inconsistent or inactive"],
    steps: [["Week 1", "Tone of voice, content pillars and the first month's plan agreed"], ["Week 2", "Scripts, filming or asset collection, and first edits"], ["Weeks 3–4", "Publishing begins; comments and messages managed"], ["Monthly", "Performance review and the next month's plan"]],
    faq: [["Do you film the content or do we supply it?", "Either. We can direct your team over a video call, work with a local crew in your city, or edit footage you already have."],
      ["Which platforms should we use?", "The platforms your customers use. For most consumer brands that is Instagram and Facebook; for business-to-business companies, LinkedIn first. We recommend a mix after the audit."],
      ["How is performance measured?", "A monthly report for each account covering followers, reach, engagement and the enquiries that came from social media, with a short commentary."]],
    technical: ["Monthly content pillars and calendar", "Short-form video edited for retention", "AI-assisted scripting and captioning, reviewed by an editor", "Community management for comments and direct messages", "A monthly dashboard: followers, reach, views, engagement and leads, per account"],
  },
  {
    slug: "seo-ai-search", group: "marketing", name: "SEO & AI Search Optimisation", aka: "search engine optimisation and generative engine optimisation (GEO)", icon: "search",
    short: "Visibility on Google, Google Maps and AI assistants such as ChatGPT and Gemini, built on a technically sound website.",
    promise: "Sustained visibility when customers search Google and Google Maps or ask AI assistants for what you sell.",
    plain: "We improve the technical health of your website, create content that answers the questions your customers ask, and keep your business information accurate across Google Business Profile and other listings. The same work makes your business easier for AI assistants such as ChatGPT, Gemini and Perplexity to cite.",
    flow: [["Technical audit", "speed, indexing, structure and errors identified and fixed"], ["Content", "pages and articles planned from search and AI-prompt research"], ["Authority and listings", "Google Business Profile, citations and reviews maintained"]],
    example: "A dental clinic wants to appear for searches such as “dentist open on Sunday near me” and in AI answers comparing local clinics. We fix technical issues on the site, publish pages for each treatment and location, complete the Google Business Profile, and track rankings and AI mentions monthly.",
    gets: ["A technical audit with fixes implemented", "Keyword and AI-prompt research", "New and improved pages and articles", "Google Business Profile and local listings optimised", "Structured data (schema) and AI-search readiness", "A monthly report: rankings, traffic, enquiries and AI mentions"],
    needs: ["Access to your website, Google Search Console and Google Business Profile", "Input on your customers' most common questions", "Realistic timelines: technical gains in weeks, competitive rankings over months"],
    highlights: ["Technical SEO and site speed", "Content and keyword strategy", "Google Business Profile and local SEO", "AI search (ChatGPT, Gemini, Perplexity)"],
    fit: ["Customers cannot find you on Google or Google Maps", "Competitors are cited by AI assistants and you are not", "Your website receives little organic traffic", "You are expanding to new cities or countries"],
    steps: [["Weeks 1–2", "Technical audit and keyword research"], ["Weeks 3–4", "Fixes implemented and content plan agreed"], ["Months 2–3", "New content published; rankings begin to move"], ["Monthly", "Rankings, traffic and AI mentions reported"]],
    faq: [["What is SEO?", "Search engine optimisation: improving your website and online presence so that it ranks higher in Google's unpaid results for the searches your customers make."],
      ["What is AI search optimisation?", "Many buyers now ask ChatGPT, Gemini or Perplexity instead of searching. These tools answer by citing a small number of sources. AI search optimisation makes your pages clear, structured and trustworthy enough to be cited. It builds on SEO rather than replacing it."],
      ["How long does SEO take?", "Technical fixes help within weeks. Ranking for competitive searches usually takes four to six months of consistent work, with progress reported every month."],
      ["Can you guarantee the first position?", "No reputable agency can, because rankings are decided by Google. We commit to the scope of work, transparent monthly reporting, and your ownership of everything we create."]],
    technical: ["Technical audit and fixes: speed, Core Web Vitals, indexing, structured data", "Content planned from search and AI-prompt research", "AI-search readiness: llms.txt, FAQ and organisation schema, consistent business details across the web", "International SEO: hreflang, country targeting and local listings", "Monthly ranking, traffic and AI-mention tracking"],
  },
  {
    slug: "influencer-marketing", group: "marketing", name: "Influencer Marketing", aka: "creator and influencer campaigns", icon: "social",
    short: "Creator campaigns planned, contracted and measured, from regional micro-influencers to established names.",
    promise: "Campaigns with creators who reach your customers, run with clear briefs, contracts, disclosure and measurable results.",
    plain: "We plan and run influencer campaigns end to end: defining the objective and audience, shortlisting creators on audience fit and authenticity, negotiating fees and usage rights, briefing and approving content, ensuring every post is properly disclosed, and reporting reach, engagement, traffic and sales. With the creator's agreement, campaign content can be reused in your advertising.",
    flow: [["Strategy and shortlist", "objective, audience, budget and a vetted creator shortlist"], ["Contracts and content", "fees, deliverables, usage rights and content approval"], ["Launch and measurement", "posts published, tracked and reported against objectives"]],
    example: "A skincare brand is launching a product in South India. We shortlist Tamil and Malayalam beauty creators with engaged local audiences, agree deliverables and usage rights, approve each script, issue tracked links and discount codes, and report reach, clicks and sales for each creator.",
    gets: ["Campaign strategy: objective, audience, platforms and budget split", "A vetted creator shortlist with audience and engagement checks", "Negotiation, contracts, deliverables and content usage rights", "Briefs, and script and content approval before publishing", "Disclosure on every sponsored post", "Tracked links and discount codes for each creator", "A campaign report: reach, engagement, clicks, sales and cost per result"],
    needs: ["The campaign objective, budget and timeline", "Product samples or access for creators where required", "Approvals on the shortlist, briefs and content within agreed timelines"],
    highlights: ["Creator discovery and vetting", "Contracts and usage rights", "Content approval and disclosure", "Results tracked by creator"],
    fit: ["You are launching a product or entering a new region", "You want credible third-party recommendations alongside advertising", "You need a steady supply of authentic content for ads", "Previous influencer spend was difficult to measure"],
    steps: [["Week 1", "Objectives, audience and budget agreed; creator search begins"], ["Week 2", "Shortlist approved; fees and deliverables agreed"], ["Weeks 3–4", "Content produced, reviewed and approved"], ["Campaign window", "Posts go live; results tracked and reported"]],
    faq: [["How do you select creators?", "On audience fit and quality rather than follower count alone: audience location, age and interests, engagement patterns, previous brand work and content standards."],
      ["How do you avoid fake followers?", "We review audience data, engagement patterns and comment quality, and request platform insights from creators before any contract is signed."],
      ["Can we reuse the content in our advertising?", "Yes, when usage rights are included in the creator's contract. We negotiate rights for the channels and the period you need."],
      ["Are sponsored posts disclosed?", "Always. Every sponsored post carries the platform's paid-partnership label or a clear disclosure, as required by ASCI guidelines in India and by advertising rules in other markets."]],
    technical: ["Creator discovery across Instagram, YouTube, LinkedIn and regional platforms", "Audience-quality review: geography, demographics, engagement rate and anomaly checks", "Contracts covering deliverables, timelines, exclusivity and usage rights", "UTM-tagged links, creator discount codes and post-level performance tracking", "Disclosure compliance under ASCI guidelines (India) and platform policies"],
  },
  {
    slug: "ecommerce-management", group: "commerce", name: "E-commerce Management", aka: "online store and marketplace management", icon: "web",
    short: "Your online store and marketplace accounts set up and managed: Shopify, WooCommerce, Amazon, Flipkart, Meesho and more.",
    promise: "Your online store and marketplace accounts run professionally: catalogue, pricing, orders, advertising and reporting handled by one accountable team.",
    plain: "We set up and manage your e-commerce operation across your own store (Shopify or WooCommerce) and the marketplaces where your customers buy, such as Amazon, Flipkart and Meesho. The service covers store set-up, product listings and catalogue quality, pricing and promotions, order and returns coordination, marketplace advertising, ratings and account health, with one consolidated sales report every month.",
    flow: [["Audit and set-up", "store, seller accounts, catalogue and integrations reviewed or built"], ["Catalogue and launch", "listings written, photographed and optimised for each channel"], ["Management and growth", "daily operations, advertising and monthly reporting by channel"]],
    example: "A home-décor brand that sells only through Instagram wants to sell nationally. We launch a Shopify store with online payments and courier integration, list the range on Amazon and Flipkart, run sponsored product ads on the best sellers, and report sales, advertising cost and returns by channel every month.",
    gets: ["Store set-up or migration on Shopify or WooCommerce, with payments, shipping and taxes configured", "Seller account onboarding on Amazon, Flipkart, Meesho and other marketplaces", "Product listings: titles, descriptions, specifications, images and enhanced (A+) content", "Pricing, offers and promotional calendar management", "Inventory sync, order processing and returns coordination with your team and logistics partner", "Marketplace advertising (Amazon Ads, Flipkart Ads) and store promotions", "Ratings, reviews and account-health monitoring", "A monthly sales report by channel: revenue, orders, advertising cost of sales and returns"],
    needs: ["Product information, pricing, GST and HSN details, and any existing photography", "Access to your store and seller accounts, or the documents needed to open them", "A named person on your team for stock, dispatch and approvals"],
    highlights: ["Shopify and WooCommerce stores", "Amazon, Flipkart and Meesho management", "Listings, pricing and promotions", "Marketplace advertising and sales reporting"],
    fit: ["You are launching an online store or moving to a new platform", "You sell on marketplaces but listings, advertising and account health need consistent attention", "You want one team accountable for online sales across channels", "You are a D2C or manufacturing brand expanding beyond offline distribution"],
    steps: [["Weeks 1–2", "Audit of current channels, catalogue and operations; channel plan agreed"], ["Weeks 2–6", "Store build or migration, marketplace onboarding and catalogue creation"], ["Launch", "Go-live with payments, shipping, taxes and tracking tested"], ["Monthly", "Operations, advertising and a channel-wise sales review"]],
    faq: [["Which platforms do you work with?", "Shopify and WooCommerce for your own store; Amazon, Flipkart, Meesho and other Indian marketplaces; and Amazon and Etsy for selling internationally. We recommend channels after reviewing your products, prices and margins."],
      ["Do you handle warehousing and delivery?", "No. We set up and coordinate shipping with your chosen logistics partner or the marketplace's fulfilment programme; your team or warehouse partner handles stock and dispatch."],
      ["How is the service priced?", "A fixed quotation for set-up, then a fixed monthly management fee. Advertising budgets are paid directly to the platforms. We do not take a percentage of sales unless that is agreed in writing."],
      ["Who owns the store and seller accounts?", "You do. Stores, seller accounts, product content and customer data are registered in your business's name."]],
    technical: ["Shopify and WooCommerce builds and migrations: themes, apps, payment gateways and courier integrations", "Marketplace catalogue management: category mapping, variations, flat-file uploads and compliance attributes", "Amazon Ads (Sponsored Products, Brands, Display) and Flipkart Ads managed against ACoS and ROAS targets", "Inventory and order sync across channels; GST-compliant invoices and HSN codes", "Store analytics and conversion tracking (GA4, Meta, Google); marketplace business reports consolidated monthly"],
  },
  {
    slug: "websites-apps", group: "commerce", name: "Website Design & Development", aka: "web design and development", icon: "web",
    short: "Corporate websites, landing pages and web applications that load fast and bring in enquiries.",
    promise: "A professional website that represents your business accurately, loads quickly on every device and converts visitors into enquiries.",
    plain: "We plan, design and build websites: corporate and product websites, campaign landing pages, multilingual sites for international markets, and web applications such as booking systems and calculators. Every site is built for speed, accessibility and search engines, with enquiry forms connected to your team, analytics configured, and an editing system your team can use. Online stores are covered under E-commerce Management.",
    flow: [["Planning", "objectives, audience, sitemap and content"], ["Design", "page designs approved before development"], ["Build and launch", "development, testing, launch and handover"]],
    example: "A multi-speciality clinic needs a new website. We structure pages by speciality and doctor, add appointment requests that reach the front desk and WhatsApp, and build the site to load quickly on mobile networks and rank for local searches.",
    gets: ["Sitemap, content structure and copywriting support", "Page designs approved before development", "A responsive, accessible website optimised for speed and search engines", "Enquiry and booking forms connected to email, WhatsApp or your CRM", "Analytics and conversion tracking", "Hosting, domain and SSL configured in your name", "Training, handover and 30 days of post-launch support"],
    needs: ["Business information, services and existing content", "Logo, brand assets and photography", "Timely feedback at the design and review stages"],
    highlights: ["Corporate and product websites", "Landing pages and microsites", "Multilingual websites", "Web applications and booking systems"],
    fit: ["Your website is outdated, slow or does not generate enquiries", "You are launching a new business, product or market", "You need landing pages for advertising campaigns", "You need a web application rather than a brochure website"],
    steps: [["Week 1", "Discovery, sitemap and content plan"], ["Weeks 2–3", "Design and approvals"], ["Weeks 3–5", "Development and content entry"], ["Launch", "Testing, speed and SEO checks, go-live and handover"]],
    faq: [["How long does a website take?", "A corporate website typically takes three to five weeks from approved content. Web applications are scoped individually and receive a fixed quotation."],
      ["Can our team update the website?", "Yes. We build on a content management system suited to your team, or provide an admin panel, and train your staff to use it."],
      ["Who owns the website?", "You do. The domain, hosting, content and code are registered to your business from the start."],
      ["Do you build online stores?", "Yes. Online stores are covered by E-commerce Management, which combines store set-up with marketplace and day-to-day store management."]],
    technical: ["Information architecture and messaging built around your customers' questions", "The right stack for the job: static for speed, WordPress for easy editing, React and Python for applications", "Core Web Vitals, accessibility and SEO built in", "Forms connected to your CRM, analytics and conversion tracking", "Hosting, SSL, backups and a 30-day warranty"],
  },
  {
    slug: "custom-software", group: "software", name: "ERP & Custom Software", aka: "ERP, CRM and custom application development", icon: "web",
    short: "ERP, CRM, client portals, dashboards and business applications built around how your company works.",
    promise: "Software built around the way you work: ERP, CRM, portals and dashboards in place of spreadsheets and separate tools.",
    plain: "We design and build business software where off-the-shelf products do not fit: ERP and inventory systems, CRMs and sales pipelines, client and vendor portals, management dashboards and internal tools, delivered as web and mobile applications. We start from how your team works today, deliver in phases, and integrate with the systems you already use, such as payment gateways, accounting software and WhatsApp.",
    flow: [["Discovery", "processes, users, data and integrations documented and agreed"], ["Phased delivery", "working software released in phases you review and test"], ["Launch and support", "data migration, training, documentation and ongoing support"]],
    example: "A solar EPC company tracks enquiries, site surveys, quotations, installations and service visits across spreadsheets and WhatsApp groups. We build one system covering the full project lifecycle, with a client portal for project status and invoices, role-based access for each team, and a dashboard for management.",
    gets: ["A documented scope: user roles, workflows and screens agreed before development", "A web application, and a mobile app where required, built in phases", "Role-based access, audit logs and secure hosting", "Integrations with payment gateways, accounting software, WhatsApp, email and existing databases", "Data migration from spreadsheets or legacy systems", "Training, user documentation and handover of source code", "Ongoing support and enhancements on a monthly plan"],
    needs: ["A process owner who can explain current workflows and approve decisions", "Sample data, documents and reports used today", "Time from key users to test each phase"],
    highlights: ["ERP and operations systems", "CRM and sales pipelines", "Client and vendor portals", "Dashboards and internal tools"],
    fit: ["Your operations run on spreadsheets, WhatsApp groups and manual follow-ups", "Off-the-shelf software does not fit how your business works", "You need a portal for clients, dealers or vendors", "Management lacks a single, current view of the business"],
    steps: [["Weeks 1–2", "Discovery workshops, process maps and a fixed-scope proposal"], ["Weeks 3–4", "Screen designs and data model, approved by you"], ["Phases of 3–6 weeks", "Each module built, tested and released"], ["After launch", "Training, support and a roadmap of enhancements"]],
    faq: [["How is a custom software project priced?", "After discovery we provide a fixed quotation for each phase, with defined deliverables. Hosting, support and enhancements are covered by a monthly plan."],
      ["Who owns the code and the data?", "You do. Source code, documentation and data are handed over, and the system runs in hosting accounts registered to your business."],
      ["Can it work with our existing software?", "Usually, yes. We integrate through APIs, scheduled imports and exports with the accounting, payment, messaging and other systems you rely on."],
      ["Do you build mobile apps?", "Yes, where a mobile app is the right tool, for example for field teams, customers or dealers. Many requirements are better met by a phone-friendly web application, which is faster to deliver and easier to maintain."]],
    technical: ["React and Python (FastAPI) web applications; installable web apps or React Native for mobile", "MongoDB, PostgreSQL or MySQL, designed for reporting and audit", "Role-based access control, audit logging, encrypted secrets and backups", "REST APIs and webhooks; integrations with payment gateways, the WhatsApp Business Platform, Google Workspace and accounting systems", "Hosting on your cloud or server with automated deployment, monitoring and documented runbooks"],
  },
  {
    slug: "ai-chatbots", group: "automation", name: "AI Chatbots & Assistants", aka: "AI chatbots, WhatsApp bots, virtual assistants and conversational AI", icon: "ai",
    short: "Chatbots for WhatsApp, Instagram, your website and your customer login that answer within seconds, in your customers' language.",
    promise: "An assistant that answers every customer within seconds, in their own language, from information you approved. When a conversation needs a person, a person takes over.",
    plain: "We build AI chatbots and assistants for WhatsApp, Instagram and Facebook messages, websites, customer logins and business software. They understand questions in everyday words, answer from information you approve, ask what your sales team needs to know, book calls and visits, and hand over to a person with the whole conversation. Every conversation is saved, and we improve the answers with you every month.",
    flow: [["A customer writes", "on WhatsApp, Instagram or your website, at any hour"], ["The assistant answers", "from approved information, and asks what your team needs to know"], ["A person takes over", "with the whole conversation, when a decision or a personal word is needed"]],
    example: "A customer asks for the price of a 5 kW solar system on WhatsApp late at night. The assistant answers at once, asks about the roof and the monthly electricity bill, books a site visit, and has the details ready for the sales team in the morning.",
    gets: ["An assistant on the channels you choose", "A list of questions and approved answers that your team can change", "Rules for when it hands over, and to whom", "Bookings in your calendar, enquiries in your CRM or sheet", "One inbox with every conversation, where a person can step in", "A test in every language before it goes live", "A monthly report: conversations, enquiries, bookings, and the questions it couldn't answer"],
    needs: ["The questions your customers ask, and your answers: prices, services, timings", "Access to WhatsApp Business, Instagram and your website", "One person who approves the answers", "Somebody who takes over when the assistant asks for help"],
    highlights: ["WhatsApp, Instagram, website and customer login", "English, Tamil, Hindi and other Indian languages", "Answers only from approved information", "A person can take over at any time"],
    fit: ["More messages arrive than your team can answer", "Customers write in the evening and at weekends", "The same questions come every day", "Enquiries from advertisements go cold before anybody calls"],
    nofit: ["You get only a few messages a day", "Every enquiry needs an expert from the first line", "Nobody could take over when a customer asks for a person"],
    steps: [["Week 1", "Collect", "We collect the questions from your chats, calls and price lists. You approve the answers."], ["Week 2", "Build", "The assistant is built and connected to your channels, your calendar and your CRM."], ["Week 3", "Test", "We test it with real questions in every language, together with your team."], ["Every month", "Improve", "We read the conversations with you, close the gaps and report the results."]],
    faq: [["Could the AI give a customer wrong information?", "It answers only from information you have approved and passes anything else to a person. Every conversation is saved, and we review them with you each month."],
      ["Which languages does it speak?", "English, Tamil, Hindi and the other large Indian languages, also when they are typed in English letters. Other languages, such as Arabic or German, are possible too. We test each language you need before the assistant goes live."],
      ["What happens when it doesn't know the answer?", "It says so and passes the conversation to a person. The question is noted. Once you have approved an answer, the assistant knows it the next time."],
      ["Can a person join the conversation?", "At any time. Your team sees every conversation, and when somebody writes, the assistant goes quiet."],
      ["Can we keep our WhatsApp number?", "Usually, yes. A number from the WhatsApp Business app can be connected to Meta's official platform. Whether the app can stay in use beside it depends on the number, so we check that before anything is changed."],
      ["How long does it take?", "About three weeks for the first version: one to collect and approve the answers, one to build and one to test with your team."],
      ["What does it cost to run?", "A fixed quotation for set-up, then a monthly fee covering hosting, AI usage, monitoring and improvements. There are no per-user licences. WhatsApp messages are charged by Meta at its own rates."],
      ["Which AI models do you use?", "Claude, ChatGPT or Gemini, selected for each task and always on business accounts. Under the terms of these accounts, your data isn't used to train the models."],
      ["Who owns the assistant?", "You do. It runs in your accounts with your data, and we document how every part works so another team could take it over."],
      ["Can we see an example?", "Yes. Dot, the assistant on this website, is built the same way: it answers questions and passes enquiries to our team."]],
    integrations: ["WhatsApp Business", "Instagram", "Facebook Messenger", "Website chat", "Google Calendar", "Calendly", "Google Sheets", "Odoo", "Your CRM or ERP", "Shopify", "WooCommerce", "Razorpay", "Stripe", "Claude", "ChatGPT", "Gemini"],
    safety: [["Approved answers only", "The assistant answers from information you sign off, and says so when it does not know."], ["A person one step away", "Complaints, special prices and anything unusual go to your team at once, with the conversation attached."],
      ["Everything recorded", "Every message, decision and hand-over is recorded and reviewed with you monthly."], ["Your accounts, your data", "It runs in your WhatsApp, CRM and Google accounts, with consent and opt-outs built in."]],
    technical: ["WhatsApp Business Platform (Meta's official API), Instagram and Messenger, website chat", "Retrieval from approved knowledge only, with rules for the hand-over to a person", "Look-ups and bookings through your systems' APIs, with the rights of the signed-in customer", "Voice messages turned into text and answered", "Claude, GPT or Gemini per task, via business API accounts, with a fallback when a provider is down", "AI access to business software through the Model Context Protocol (MCP), with rights, approvals and a log for each connection"],
  },
  {
    slug: "ai-automation", group: "automation", name: "AI Automation", aka: "workflow automation, AI agents and business process automation", icon: "ai",
    short: "Follow-ups, documents, reports and reminders that run by themselves across the tools you already use.",
    promise: "Routine work that runs by itself: enquiries sorted, reminders sent, documents read and reports written. Your team decides and approves.",
    plain: "We find the routine work that costs your team the most hours and let it run by itself. An automation starts when something happens, such as a new enquiry, a supplier's invoice or a Monday morning. It collects what is needed, lets AI read, sort or write where that helps, updates your systems, and stops for a person where money, a promise or a customer's trust is involved. Everything it does is recorded.",
    flow: [["Something happens", "an enquiry, an email, a payment or a date"], ["The work runs", "information is collected, read, sorted, written and entered"], ["A person approves", "where money, a promise or a customer is involved"]],
    example: "A distributor receives supplier invoices by email and on WhatsApp. The automation reads each one, compares it with the purchase order and the goods received, and enters it in the accounts. If a price or a quantity differs, it stops and asks the buyer. The accountant approves the payment.",
    gets: ["A list of your routine tasks, with the hours each one costs", "Automations built in your own accounts", "Approval steps wherever money or a promise is involved", "A message when something needs a person", "A record of every run", "Documentation that another team could work with", "A monthly review: hours saved, exceptions and the next task"],
    needs: ["An hour with each person who does the work today", "Real examples: invoices, forms, reports and emails", "Access to the tools involved", "Somebody who decides on the approval rules"],
    highlights: ["Follow-ups and reminders", "Invoices, receipts and forms read and entered", "Reports written from your own figures", "Approval by a person where it matters"],
    fit: ["Your team copies information from one tool into another", "Quotations and bills are followed up when somebody remembers", "Weekly reports take hours", "Invoices and receipts are typed in by hand"],
    nofit: ["The task comes up a few times a year", "Every case is different and nobody can say what the rule is", "The records aren't in any system yet: then the system comes first"],
    steps: [["Week 1", "Map", "We go through the work with the people who do it, count the hours and choose the first task."], ["Week 2", "Build", "The automation is built and connected to your tools, with its approval steps."], ["Week 3", "Run beside", "It runs beside your team, who check every result before we rely on it."], ["Every month", "Extend", "We compare the hours, look at the exceptions and choose the next task."]],
    faq: [["What can be automated in a company like ours?", "Usually follow-ups, reminders, reports and data entry from invoices and forms. In the free audit we look for the tasks that cost the most hours, and tell you where automation pays off and where it doesn't."],
      ["Which tools can it connect to?", "WhatsApp Business, Gmail and Google Workspace, Google Sheets, Odoo and other CRMs, Shopify, WooCommerce, Razorpay, Stripe, Calendly, advertising accounts and custom systems. If a tool can't be connected, we say so before you pay for anything."],
      ["What happens when something goes wrong?", "The automation stops at that step, keeps what it has and tells your team and ours. The case waits for a person."],
      ["Do we lose control?", "No. You decide which steps need an approval, you can pause an automation at any time, and every run is recorded."],
      ["How do we know that it pays off?", "Before we build, we write down how many hours the task takes today. After the first month we compare."],
      ["Is that the same as an ERP?", "No. An ERP is the system your records live in. Automation moves the work along, inside that system or between several. If your records are spread over spreadsheets, we may suggest starting with the system."],
      ["What does it cost to run?", "A fixed quotation for set-up, then a monthly fee covering hosting, AI usage, monitoring and improvements. There are no per-user licences."],
      ["Who owns the automations?", "You do. They run in your accounts with your data, and we document how every part works so another team could take them over."]],
    integrations: ["WhatsApp Business", "Gmail and Google Workspace", "Google Sheets", "Odoo", "Your CRM or ERP", "Shopify", "WooCommerce", "Razorpay", "Stripe", "Meta and Google Ads", "Calendly", "Slack", "n8n", "Claude", "ChatGPT", "Gemini"],
    safety: [["Approval by a person", "Payments, discounts and new kinds of messages to customers wait until somebody approves them."], ["It stops when in doubt", "If a figure doesn't match or a document can't be read, the case goes to a person."],
      ["Everything recorded", "Each run shows what came in, what was done and who approved it."], ["Your accounts, your data", "It runs in your accounts, and you can pause it at any time."]],
    technical: ["Workflows on n8n, hosted in your account, documented and portable", "Documents read with AI and checked against your records", "Webhooks, APIs and scheduled jobs, with retries and alerts", "Lead scoring, routing and follow-up sequences", "Offline conversions sent back to Google and Meta", "Claude, GPT or Gemini per task, via business API accounts"],
  },
  {
    slug: "branding-design", group: "marketing", name: "Branding & Design", aka: "brand identity and graphic design", icon: "brand",
    short: "Brand strategy, logo and identity systems, packaging and marketing collateral.",
    promise: "A brand identity that positions your business clearly and is applied consistently across every touchpoint.",
    plain: "We develop brand strategy and visual identity: naming where needed, positioning and messaging, logo and identity systems, colour and typography, brand guidelines, packaging, and marketing collateral such as brochures, presentations, signage and social media templates.",
    flow: [["Discovery and strategy", "audience, competitors, positioning and messaging"], ["Identity design", "logo concepts, colour, typography and visual language"], ["Rollout", "guidelines, templates, packaging and collateral"]],
    example: "A regional food brand is moving into modern retail. We refine its positioning, design a new logo and pack system for the range, and supply print-ready artwork, brand guidelines and templates for its sales and social media teams.",
    gets: ["Brand strategy: positioning, messaging and tone of voice", "Logo and identity system with colour and typography", "Brand guidelines", "Packaging and label design, print-ready", "Brochures, catalogues, presentations and stationery", "Social media and advertising templates", "All source files and usage rights"],
    needs: ["Background on your business, customers and competitors", "Decision-makers available at the concept and refinement stages", "Product specifications and printer requirements for packaging"],
    highlights: ["Brand strategy and naming", "Logo and identity systems", "Packaging and labels", "Collateral and templates"],
    fit: ["You are launching a new company, product or range", "Your brand looks inconsistent or dated", "You are entering new markets or channels such as modern retail or export", "You need packaging that meets retail and labelling requirements"],
    steps: [["Week 1", "Discovery: business, audience and competitors"], ["Weeks 2–3", "Creative directions presented and one selected"], ["Weeks 3–5", "Refinement and application across key materials"], ["Handover", "Guidelines, templates and source files"]],
    faq: [["What does a brand identity project cost?", "It depends on scope, from a logo and core identity to a complete system with packaging. We provide a fixed quotation after the discovery call."],
      ["How many logo concepts will we see?", "Typically two to three distinct creative directions, followed by refinement of the one you choose. The exact number is stated in the quotation."],
      ["Do we own the final designs?", "Yes. On final payment you receive all source files and full rights to use the identity."],
      ["Can you work to packaging regulations?", "Yes. We design to the label requirements that you or your regulatory adviser specify, such as FSSAI and Legal Metrology declarations in India, and agree the specifications with your printer."]],
    technical: ["Positioning workshops and competitor audits", "Logo, identity and typography systems with a brand book", "Packaging dielines, print-ready artwork and printer coordination", "Presentation, brochure and catalogue design", "Social media, advertising and stationery templates (Figma, Canva, Adobe)"],
  },
  {
    slug: "video-production", group: "marketing", name: "Video Production", aka: "corporate, product and advertising video", icon: "brand",
    short: "Corporate films, product videos, advertisements and short videos, scripted, filmed and edited.",
    promise: "Professionally produced video for advertising, sales and communications, from script to final delivery in every format you need.",
    plain: "We produce video end to end: concept and script, storyboard, casting and locations, filming, editing, motion graphics, voice-over, subtitles and licensed music. Typical work includes advertisements, product and explainer videos, corporate and facility films, customer testimonials, event coverage and short-form content for Instagram, YouTube and LinkedIn, delivered in the formats and languages each channel requires.",
    flow: [["Pre-production", "concept, script, storyboard and shoot plan approved"], ["Production", "filming on location or in a studio, with crew and equipment"], ["Post-production", "editing, graphics, sound, subtitles and final formats"]],
    example: "A manufacturer needs a factory film for distributors and trade shows. We write the script with the management team, film the plant and products over two days, and deliver a three-minute film, a sixty-second version and short vertical clips with English and Tamil subtitles.",
    gets: ["Concept, script and storyboard for approval", "Shoot planning: crew, equipment, locations and talent", "Filming on location or in a studio", "Editing, colour, motion graphics and sound design", "Voice-over and subtitles in the languages you need", "Final files in every aspect ratio required (16:9, 9:16, 1:1)", "Licensed music and footage, documented for commercial use"],
    needs: ["A brief: purpose, audience, key messages and where the video will be used", "Access to locations, products and people for filming", "Consolidated feedback at the script, rough-cut and final-cut stages"],
    highlights: ["Advertisements and product videos", "Corporate and facility films", "Short-form social content", "Multilingual versions and subtitles"],
    fit: ["You need professional video for advertising, sales or recruitment", "Your product is easier to show than to describe", "You need regular short-form content to a consistent standard", "You are launching in new markets and need versions in other languages"],
    steps: [["Week 1", "Brief, concept and script"], ["Week 2", "Storyboard, shoot plan and pre-production"], ["Shoot", "Filming days as scoped"], ["Weeks 3–4", "Editing, review rounds and final delivery"]],
    faq: [["How much does a video cost?", "It depends on length, locations, crew and post-production. After the brief we provide a fixed quotation that lists every deliverable."],
      ["How many revisions are included?", "Two rounds of revisions, at the rough-cut and final-cut stages, are standard. The number is stated in the quotation."],
      ["Do you produce videos in Indian languages?", "Yes. We produce and subtitle videos in English, Tamil, Hindi and other languages, with native speakers checking every line."],
      ["Who owns the footage?", "You own the final videos. Handover of raw footage and the terms of any stock footage or music licences are set out in the quotation."]],
    technical: ["Professional camera, lighting and audio equipment; aerial footage where permitted", "Editing and colour grading; motion graphics and animation", "Voice-over, subtitles (SRT) and dubbing in multiple languages", "Masters for YouTube, Instagram, LinkedIn, events and broadcast", "AI-assisted variations for advertising tests, reviewed by an editor"],
  },
];

// in the order of the line; within a part, the order written above
export const services = [..._services].sort((a, b) => stages.findIndex((x) => x.key === a.group) - stages.findIndex((x) => x.key === b.group));

// the example screen on a service page (screens.mjs) and the words beside it; and which services go well with it
export const showcase = {
  "social-content": ["calendar", "The month on one page", "You see every reel, post, story and advertisement before it goes out, and approve or change it with one tap."],
  "ecommerce-management": ["online-stores"], "websites-apps": ["website-calculators"], "custom-software": ["contractor-erp"], "ai-chatbots": ["ai-access"],
};
export const pairs = {
  "performance-ads": ["websites-apps", "ai-chatbots", "social-content"], "social-content": ["video-production", "influencer-marketing", "performance-ads"],
  "seo-ai-search": ["websites-apps", "performance-ads", "social-content"], "influencer-marketing": ["social-content", "video-production", "performance-ads"],
  "branding-design": ["websites-apps", "video-production", "social-content"], "video-production": ["social-content", "performance-ads", "branding-design"],
  "ecommerce-management": ["performance-ads", "custom-software", "websites-apps"], "websites-apps": ["seo-ai-search", "ai-chatbots", "performance-ads"],
  "ai-chatbots": ["ai-automation", "performance-ads", "custom-software"], "ai-automation": ["ai-chatbots", "custom-software", "performance-ads"], "custom-software": ["ai-automation", "websites-apps", "ecommerce-management"],
};

// solutions that belong together ("Goes well with" on a solution's page)
export const solPairs = {
  "whatsapp-assistant": ["ai-access", "customer-logins", "online-stores"], "ai-access": ["whatsapp-assistant", "customer-logins", "group-management-system"],
  "contractor-erp": ["customer-logins", "website-calculators", "ai-access"], "solar-business-software": ["website-calculators", "customer-logins", "whatsapp-assistant"],
  "retail-wholesale-erp": ["online-stores", "ai-access", "whatsapp-assistant"], "property-management-software": ["customer-logins", "whatsapp-assistant", "ai-access"],
  "group-management-system": ["ai-access", "contractor-erp", "retail-wholesale-erp"], "online-stores": ["retail-wholesale-erp", "whatsapp-assistant", "customer-logins"],
  "website-calculators": ["whatsapp-assistant", "customer-logins", "online-stores"], "customer-logins": ["whatsapp-assistant", "ai-access", "contractor-erp"],
};

// which photograph (photos.json) goes with a service, a solution, a page. Real scenes from daily work; hands, places and machines rather than faces.
export const photoOf = {
  "performance-ads": "crowd", "social-content": "phone", "seo-ai-search": "library", "influencer-marketing": "camera", "branding-design": "screenprint", "video-production": "clapper",
  "ecommerce-management": "parcel", "websites-apps": "sketch", "ai-chatbots": "table", "ai-automation": "press", "custom-software": "workshop",
  "whatsapp-assistant": "crowd", "ai-access": "desk", "contractor-erp": "site", "solar-business-software": "roof", "retail-wholesale-erp": "warehouse", "property-management-software": "housing",
  "group-management-system": "containers", "online-stores": "clothes", "website-calculators": "sketch", "customer-logins": "paying",
  // articles
  "first-five-ai-automations": "switches", "geo-vs-seo": "library", "answer-every-lead-in-60-seconds": "clock", "creative-testing-system": "clapper", "get-cited-by-ai-assistants": "desk",
  "website-speed-is-a-sales-problem": "sketch", "what-should-a-lead-cost": "paying",
};
export const industryPhotos = { "Electrical contracting": "switches", "Solar power": "roof", "Retail and wholesale": "warehouse", Property: "housing", Manufacturing: "workshop", Fashion: "clothes" };

// objectives → the service that addresses them (services page and the assistant's facts)
export const needs = [
  ["Increase qualified enquiries and sales from advertising", "performance-ads"],
  ["Build a consistent presence on social media", "social-content"],
  ["Rank on Google and be cited by AI assistants", "seo-ai-search"],
  ["Reach customers through creators and influencers", "influencer-marketing"],
  ["Sell online through our own store and marketplaces", "ecommerce-management"],
  ["Launch or rebuild the company website", "websites-apps"],
  ["Replace spreadsheets with an ERP, CRM or portal", "custom-software"],
  ["Answer every enquiry within seconds, at any hour", "ai-chatbots"],
  ["Automate follow-ups, reports and data entry", "ai-automation"],
  ["Establish a professional brand identity", "branding-design"],
  ["Produce video for advertising and communications", "video-production"],
];

// words customers hear from agencies, explained
export const glossary = [
  ["Lead", "Someone who has shown interest and shared how to reach them, like a name and phone number. We also call it an enquiry."],
  ["Cost per lead", "What you spend on ads divided by the enquiries they bring. If 10,000 in ads brings 50 enquiries, each cost 200."],
  ["SEO", "Search engine optimisation: improving your website so it shows up higher on Google, without paying per click."],
  ["AI search", "Getting your business mentioned when people ask ChatGPT, Gemini or Perplexity a question instead of searching Google."],
  ["Landing page", "A single web page made for one ad or offer, with one clear thing to do, like “Get a quote”."],
  ["CRM", "Your list of customers and enquiries, and what happens next with each. It can be as simple as a Google Sheet."],
  ["Reels", "Short, upright videos, usually under a minute, on Instagram, Facebook and YouTube."],
  ["AI chatbot, AI assistant", "Software that reads what a customer writes and answers in everyday language, using only information you've approved."],
  ["AI agent", "An AI assistant that can also act in your systems, such as looking up stock or preparing an order, within the rights you give it."],
  ["Automation", "Work that runs by itself when something happens, like a reminder three days after a quotation. A person steps in where a decision is needed."],
  ["Marketplace", "A platform where many sellers list products, such as Amazon, Flipkart or Meesho, as opposed to your own online store."],
  ["ROAS / ACoS", "Return on ad spend: sales divided by advertising cost. ACoS is the reverse, advertising cost as a percentage of sales, used on Amazon."],
  ["ERP", "Enterprise resource planning: one system for operations such as inventory, purchasing, projects, billing and reporting."],
  ["Influencer marketing", "Paid partnerships with creators who publish content about your product to their audience, disclosed as advertising."],
];


// how an engagement runs: what we do, and what you hold in your hands after each step
export const steps = [
  { n: "1", title: "Audit", when: "Days 1 to 5", text: "We review your website, your visibility on Google and in AI answers, your social media and your ads. For software, we look at how work moves through your office today.", get: "A written report and a 30-minute call. Free, whether or not you work with us." },
  { n: "2", title: "Plan", when: "Days 5 to 10", text: "We set out what we would do in the next 90 days, what it costs and which numbers we will be judged on.", get: "A plan and one fixed quotation in your currency." },
  { n: "3", title: "Build", when: "Days 10 to 30", text: "We set up campaigns, pages, stores, content and assistants. Software is delivered in phases of three to six weeks.", get: "Every part to approve before it goes live." },
  { n: "4", title: "Grow", when: "From day 30", text: "We improve what is running every week and go through the results with you every month. What works gets more, what doesn't gets stopped.", get: "A client login with current figures, and a monthly review." },
];

// ---------- AI first ----------
// station by station (home page): what AI does, what stays with people
export const aiSteps = {
  marketing: ["Drafts versions of ads and posts, and watches spending and search rankings all day.", "Choose the message, the pictures and where the budget goes."],
  commerce: ["Writes first drafts of product pages, and checks every page for speed and errors.", "Design the site, check the facts and approve each page."],
  automation: ["Answers customers within seconds, books the next step and follows up on open quotations.", "Take over for special prices, complaints and anything unusual."],
  software: ["Reads invoices and receipts, prepares reports and answers questions about your figures.", "Approve payments, and decide what the figures mean."],
};
// service by service (AI-first page)
export const aiWork = {
  "performance-ads": ["Drafts versions of each ad, compares the results and reports unusual spending the same day.", "Set the strategy and the budget, and decide what runs and what stops."],
  "social-content": ["Suggests topics, drafts captions and scripts, adds subtitles and prepares each size.", "Film, edit, check every post and answer the comments that need a person."],
  "seo-ai-search": ["Checks every page, groups the searches your customers make and notes whom AI assistants name.", "Decide what is worth writing, and add what only your company knows."],
  "influencer-marketing": ["Compares creators and looks for signs of bought followers.", "Choose, negotiate and approve every post."],
  "branding-design": ["Shows directions early, and prepares sizes and variations.", "Design the identity and check that it is original."],
  "video-production": ["Drafts scripts and storyboards, adds subtitles and cuts a version for each format.", "Direct, film and edit."],
  "ecommerce-management": ["Drafts listings, finds gaps in the catalogue, and watches stock, prices and reviews.", "Set prices and offers, and approve each listing."],
  "websites-apps": ["Speeds up the code and the first drafts, and tests pages for errors and speed.", "Plan, design, review the code and approve each page."],
  "ai-chatbots": ["Answers your customers, asks what your team needs to know and books the next step.", "Approve the answers, read the conversations and take over."],
  "ai-automation": ["Reads, sorts, enters, reminds and reports.", "Set the rules, and approve payments and exceptions."],
  "custom-software": ["Speeds up development and testing, and answers questions about the figures in your system.", "Learn how your company works, design the system and test it with your team."],
};
export const aiMeans = [
  ["Work is ready sooner", "First drafts, versions and checks take minutes. People spend their time on the idea, the design and your customers."],
  ["Routine doesn't fill the hours", "Copying, sorting, formatting and reporting run by themselves, so that people work on what needs a person."],
  ["Somebody is always watching", "Enquiries, spending and websites are watched day and night, and a person is told when something is off."],
  ["People answer for the result", "Nothing is published before a person has approved it, and you know who that is. An assistant answers only from information that you approved."],
];
// example conversations: in = the customer, out = the assistant, ev = what runs in the background. The third text is the English for the reader.
export const demos = [
  { key: "solar", tab: "Solar installer", lang: "en", who: "A solar installer", where: "Assistant on WhatsApp",
    talk: [["in", "Hi, do you install rooftop solar for factories?"], ["out", "Yes, we do. To size it properly: what is your monthly electricity bill, roughly, and where is the site?"],
      ["in", "Around ₹3 lakh a month. The factory is in Coimbatore."], ["ev", "Checks the engineer's calendar for Coimbatore"],
      ["out", "Thank you. Shall I book a free site survey? Our engineer is free on Tuesday at 11 am or Thursday at 4 pm."], ["in", "Tuesday works"],
      ["out", "Booked for Tuesday, 11 am. You will get a confirmation here with the engineer's name and number."]],
    end: ["New enquiry, site survey booked for Tuesday, 11 am", "Saved in the CRM and sent to the sales team"] },
  { key: "clinic", tab: "Clinic, in Tamil", lang: "ta", who: "A dental clinic", where: "Assistant on WhatsApp, in Tamil",
    talk: [["in", "வணக்கம், நாளைக்கு டாக்டரைப் பார்க்க முடியுமா? பல் வலிக்குது.", "Hello, can I see the doctor tomorrow? I have a toothache."], ["ev", "Looks up the free times for tomorrow"],
      ["out", "வணக்கம். நாளை காலை 10.30 அல்லது மாலை 5 மணிக்கு நேரம் இருக்கிறது. எது வசதியாக இருக்கும்? உங்கள் பெயரையும் சொல்லுங்கள்.", "Hello. Tomorrow we have time at 10.30 am or 5 pm. Which suits you? And your name, please."],
      ["in", "சாயங்காலம் 5 மணிக்கு வரேன். பேரு கவிதா.", "I'll come at 5 in the evening. My name is Kavitha."],
      ["out", "சரி கவிதா, நாளை மாலை 5 மணிக்குப் பதிவு செய்துவிட்டேன். வலி அதிகமானால் உடனே கிளினிக்கை அழையுங்கள்.", "All right, Kavitha, you are booked for tomorrow at 5 pm. If the pain gets worse, please call the clinic at once."]],
    end: ["Appointment for Kavitha, tomorrow at 5 pm", "In the calendar of the front desk, which reads the conversation in English"] },
  { key: "shop", tab: "Online shop, in Hindi", lang: "hi-Latn", who: "An online saree shop", where: "Assistant on Instagram, in Hindi",
    talk: [["in", "Mera order kab tak aayega? Order number 1042", "When will my order arrive? Order number 1042"], ["ev", "Looks up order 1042 in the shop"],
      ["out", "Namaste! Aapka order kal nikal chuka hai aur Thursday tak pahunch jaayega. Tracking link bhej doon?", "Hello! Your order left yesterday and will arrive by Thursday. Shall I send the tracking link?"],
      ["in", "Haan. Yahi saree blue mein bhi hai kya?", "Yes. Is this saree also available in blue?"], ["ev", "Checks the stock: three left in blue"],
      ["out", "Link bhej diya hai. Blue mein 3 pieces bache hain. Ek aapke liye rakh doon?", "I have sent the link. There are 3 left in blue. Shall I keep one for you?"], ["in", "Haan, rakh do", "Yes, please"]],
    end: ["One saree in blue reserved until 9 pm", "Payment link sent, stock updated in the shop"] },
  { key: "team", tab: "Your own team", lang: "en", who: "A distributor's sales team", where: "Assistant for employees", asks: "Employee",
    talk: [["in", "Dealer price for the 1.5 HP pump, and how many do we have?"], ["ev", "Looks in the price list and in the stock of every branch"], ["out", "₹8,450 plus GST from 25 pieces. In stock: 62 in Erode and 14 in Salem."],
      ["in", "Reserve 25 for our dealer in Salem"], ["out", "I have prepared it: 25 pieces from Erode, because Salem has only 14. Shall I send it to your manager for approval?"], ["in", "Yes"], ["out", "Sent. As soon as it is approved, the dealer gets the confirmation."]],
    end: ["Reservation of 25 pumps, waiting for approval", "The assistant has the same rights as the employee who asks"] },
];
// where a chatbot answers: place, what it does there, what it is good for
export const aiKinds = [
  ["WhatsApp", "Answers on your business number, through Meta's official platform. It understands text and voice messages, sends what you have approved and follows up.", "Sales enquiries, bookings and order questions"],
  ["Instagram and Facebook", "Answers direct messages, and people who write after seeing an advertisement or a story.", "Online shops, restaurants, clinics and courses"],
  ["Your website", "Answers visitors while they are interested and takes their details, so that a visit becomes an enquiry.", "Solar, property, software and other longer decisions"],
  ["Your customer login", "Answers signed-in customers about their own orders, bills, projects and tickets. It never sees anybody else's.", "Fewer calls about orders, bills and progress"],
  ["Your own team", "Answers from your price lists, procedures and manuals, so that nobody has to search or ask a colleague.", "Sales counters, field staff and new employees"],
  ["Your business software", "Connects an AI assistant to your ERP. You ask for sales, stock or open bills in everyday words, with the rights of your own login.", "Owners and managers"],
];
export const botChoice = [
  ["How customers ask", "They tap a button or choose from a list", "They write or speak in everyday words"],
  ["Languages", "Each one is built separately", "It answers in the language the customer uses"],
  ["A question nobody planned", "Back to the menu", "An approved answer, or a person"],
  ["Orders, stock and appointments", "Simple look-ups", "Looked up in your system during the conversation"],
  ["Right for", "One fixed task, such as choosing a branch or a time", "Enquiries, advice, bookings and service"],
];
// automation: what happens, what runs by itself, what stays with the team. The home page shows the first five.
export const aiRuns = [
  ["An enquiry comes in from an advertisement", "It is answered, saved in the CRM with the campaign it came from, and given to the right person", "Calls the buyer"],
  ["A quotation has had no answer for three days", "The customer gets a friendly reminder, the salesperson a note", "Decides what to offer"],
  ["A supplier's invoice arrives by email", "It is read, compared with the purchase order and entered in the accounts", "Approves the payment"],
  ["A bill is overdue", "A reminder with a payment link goes out on WhatsApp and by email", "Calls if it stays unpaid"],
  ["Monday, eight in the morning", "Last week's advertising, enquiries, sales and stock are summed up on one page", "Decides what changes this week"],
  ["An employee sends a photo of a receipt", "Date, amount and GST are read and the claim is filled in", "Approves the claim"],
  ["Stock falls below the minimum", "An order to the supplier is prepared with the usual quantity", "Checks and sends it"],
  ["A machine is due for service", "The customer is offered a date and the technician gets the job", "Makes the visit"],
  ["A job is finished", "The customer gets a thank-you and a request for a review", "Answers critical reviews personally"],
];
export const aiTeams = [
  ["Sales", ["Enquiries from ads, website and WhatsApp in one list, sorted by need and place", "Reminders for open quotations", "First draft of an offer from the notes of a visit"]],
  ["Marketing", ["A weekly summary of advertising, enquiries and sales", "First drafts of posts and emails, checked by a person", "Sales reported back to the ad platforms, so that they look for similar buyers"]],
  ["Customer service", ["Order status sent before the customer asks", "Service visits offered when they are due", "Requests for a review after a finished job"]],
  ["Accounts", ["Invoices and receipts read and entered", "Payment reminders with a payment link", "Bills for maintenance contracts made on time"]],
  ["Purchasing and stock", ["Orders prepared when stock runs low", "Goods received checked against the order", "Prices from several suppliers side by side"]],
  ["Office", ["Leave, expenses and approvals without paper", "Reminders for licences, insurance and domains", "Documents filed, and found by what is in them"]],
];
// one enquiry followed through the line (AI-first page): part of the line, then [when, what happens, who does it: "auto" or "person"]
export const aiTrace = [
  ["marketing", [["Tuesday, 9:40 pm", "A factory owner sees your advertisement. AI drafted the versions, your marketer chose this one.", "person"]]],
  ["commerce", [["9:41 pm", "The page opens at once and shows what a factory of this size could save. The owner taps on WhatsApp.", "auto"]]],
  ["automation", [["9:42 pm", "The assistant answers, asks for the electricity bill and the place, and offers two dates.", "auto"], ["9:46 pm", "The site survey is booked. The enquiry is in the CRM, with the campaign it came from.", "auto"],
    ["Wednesday, 8:30 am", "Your sales manager reads a summary of five lines and calls.", "person"], ["The day before the visit", "The customer gets a reminder with the engineer's name and number.", "auto"]]],
  ["software", [["After the survey", "The quotation is drafted from the engineer's figures. Your sales manager checks and sends it.", "person"], ["Three days later", "No answer yet. The customer gets a friendly reminder, and your manager a note.", "auto"],
    ["Signed online", "Project, purchase list and first invoice are created.", "auto"], ["Paid", "The payment is matched with the invoice, and the sale is reported to the advertising account, so that the budget goes where buyers come from.", "auto"]]],
];
// AI that can be looked at or tried: title, text, [link or "chat", label], the solution it belongs to
export const aiSee = [
  ["Try one here", "Dot, the assistant on this website, answers questions about our services, our solutions and our terms, and passes enquiries to our team.", ["chat", "Ask Dot"]],
  ["On WhatsApp", "The assistant answers first, and a person takes over in the same conversation.", ["/solutions/whatsapp-assistant/", "See the WhatsApp assistant"], "whatsapp-assistant"],
  ["In your business software", "You ask for sales, stock or open bills in everyday words. What reaches a customer waits until a person approves it.", ["/solutions/ai-access/", "See how AI access works"], "ai-access"],
  ["In the customer login", "Customers ask about their own orders, bills and projects, in 13 languages.", ["/solutions/customer-logins/", "See the customer login"], "customer-logins"],
];
export const aiNever = ["Promise a price, a date or a discount that nobody approved", "Publish a post, a page or an advertisement", "Pay a bill or change bank details", "Decide about people, such as whom to hire", "Deal with a serious complaint alone"];
export const aiData = [
  ["Business accounts only", "We use the paid business services of the AI providers. Under their terms, your data isn't used to train their models."],
  ["Only what is needed", "An assistant gets the information for its task. Passwords and card numbers are never part of it."],
  ["Rights like a person", "It sees what the person asking may see, and nothing more."],
  ["Everything recorded", "Every conversation and every action can be read afterwards."],
  ["An off switch", "You can pause an assistant or an automation at any time."],
];
export const aiStart = [
  { title: "Free audit", when: "Days 1 to 5", text: "We look at your enquiries, your routine work and your systems, and list where AI would pay off and where it wouldn't.", get: "A written list, sorted by benefit." },
  { title: "One task first", when: "About three weeks", text: "We build one chatbot or one automation at a fixed price, and test it with your team.", get: "A tested assistant or automation, approved by you." },
  { title: "Measure", when: "After the first month", text: "We count what it answered, what it saved and what it missed.", get: "A short report with the figures." },
  { title: "Extend or stop", when: "Month by month", text: "If it pays off, the next task follows. If it doesn't, you stop with 30 days' notice.", get: "Everything we built stays yours." },
];
export const aiFaqs = [
  ["Will AI replace our staff?", "That isn't what we build it for. It takes over first answers, copying, reminders and reports, so that your people have time for customers and decisions."],
  ["Which AI do you use?", "Claude, ChatGPT or Gemini, selected for each task and always on business accounts. If a better or cheaper model appears, we can change it without rebuilding the rest."],
  ["What happens with our data?", "It stays in your accounts. We send the AI provider only what a task needs, through business accounts whose terms rule out training on your data. What is recorded, and for how long, is agreed before we start."],
  ["What if the AI makes a mistake?", "That is why it answers only from approved information, stops for a person where money or a promise is involved, and is checked every month. The record shows what happened, and we correct the cause."],
  ["Do we need new software?", "Usually not. We connect what you have: WhatsApp, Google Workspace, your CRM, your shop or your ERP. If a tool can't be connected, we say so before you pay for anything."],
  ["Do customers know that they are talking to an AI?", "Yes. The assistant introduces itself as one, and a customer can ask for a person at any time."],
  ["What does it cost?", "A fixed quotation for set-up, then a monthly fee covering hosting, AI usage, monitoring and improvements. WhatsApp messages are charged by Meta at its own rates."],
];

export const values = [
  ["Evidence first", "We report enquiries, sales and cost. When something can't be measured, we say so."],
  ["Plain language", "Plans and reports that anyone in your company can read."],
  ["What is yours stays yours", "Accounts, code, content and data are in your name from the first day."],
  ["Long relationships, short contracts", "Monthly terms mean that we have to earn every month again."],
];

// what we have built and delivered so far, and for which kinds of companies. Counted by hand when something new goes live; the names stay with us.
export const built = [[7, "business system"], [6, "online store"]];
export const industries = ["Electrical contracting", "Solar power", "Retail and wholesale", "Property", "Manufacturing", "Fashion"];

// why dotindot: every reason comes with something you can check ({services} and {built}: the numbers from this file)
export const reasons = [
  { title: "One team for the whole line", text: "Marketing, website, store, assistant and software are planned together. When an enquiry gets lost on the way, there is one team to ask.", proof: "{services} services, one project lead and one quotation.", link: ["/services/", "See all services"] },
  { title: "AI first, people in charge", text: "For every task we ask what AI can do well and what has to stay with a person. It drafts, answers, checks and keeps watch, so work moves faster. People decide, and nothing is published without their approval.", proof: "We show you, service by service, what AI does and what people do.", link: ["/ai-first/", "How the work is divided"] },
  { title: "We build the business behind the brand", text: "Many agencies stop at the enquiry. We also build the system that quotes, delivers, bills and serves.", proof: "{built} delivered.", link: ["/solutions/", "See the solutions"] },
  { title: "Technology you can take over", text: "We build with common, open technology and write down how it works. If you ever change your partner, another team can carry on from there.", proof: "Every solution says what it is built with.", link: ["/solutions/#technology", "See the technology"] },
  { title: "You see every step", text: "Your login shows progress, approvals, invoices and results at any time, on the computer and on the phone.", proof: "Once a month we go through the figures with you.", link: ["/process/", "How we work"] },
  { title: "Clear terms", text: "Fixed quotations, and monthly services with 30 days' notice. We never take a percentage of your advertising budget.", proof: "Accounts, code and content are in your name.", link: ["/process/#terms", "Read our terms in short"] },
];

// what our solutions are built with (solutions page)
export const technology = [
  ["Screens", "React and TypeScript. They work on computers and phones, and can be installed like an app."],
  ["Server", "Python (FastAPI) or Node.js, with documented interfaces (REST, webhooks) for your other systems."],
  ["Database", "MongoDB, MySQL or PostgreSQL, chosen by the size of the system and the reports you need."],
  ["AI", "Claude, GPT or Gemini, chosen for each task and used through business accounts. Business software is connected through MCP."],
  ["Messages", "WhatsApp Business Platform, Instagram, email and notifications on the phone."],
  ["Payment", "UPI, Razorpay and Stripe. Invoices with GST as PDF."],
  ["Hosting", "On a server in your name, with SSL, updates, monitoring and a backup every night."],
  ["Security", "A role for every login, sign-in with a second step, encrypted passwords and keys, and a record of every change."],
];

// several vendors or one team (why page, home page)
export const compare = [
  ["Who is responsible", "Each vendor for its own part", "One team for the result"],
  ["An enquiry arrives", "In an inbox, a phone or a sheet, depending on who ran the campaign", "In one system, with the campaign it came from"],
  ["Something has to change", "Several calls and several quotations", "One contact and one quotation"],
  ["Reports", "One from each vendor, often with figures that don't match", "One report, from the advertisement to the invoice"],
  ["Use of AI", "Decided by each vendor for itself", "One set of rules, which you can read"],
  ["Advertising budget", "Often a percentage on top", "Paid by you to the platforms. Our fee is fixed"],
  ["Accounts, code and content", "Sometimes held by the vendor", "In your name from the first day"],
];

// our terms in short (how we work)
export const terms = [
  ["Quotation", "Fixed, after a free audit"],
  ["Monthly services", "Month to month, with 30 days' notice"],
  ["Projects", "Fixed scope and price, delivered in phases"],
  ["Advertising budget", "Paid by you directly to Google, Meta and the others"],
  ["Ownership", "Accounts, code, content and data are yours"],
  ["Extra work", "Quoted and approved before we start"],
  ["Replies", "Within one working day"],
];
export const monthly = ["Current figures in your client login, at any time", "A monthly review: the results, what we learned and what comes next", "Content, tests and improvements, planned a month ahead", "One project lead who knows your account, with specialists behind", "Replies within one working day, by email or WhatsApp"];
export const never = ["Take a percentage of your advertising budget", "Tie you to a yearly contract", "Send reports made of screenshots and jargon", "Publish anything you haven't approved", "Hold back your accounts, code or content"];

// what the team is made of (no names on the website)
export const roles = [
  ["Project lead", "Your contact. Knows the plan, the figures and what is due next."],
  ["Marketing", "Advertising, search, social media and creators."],
  ["Content and design", "Copy, brand, graphics and video."],
  ["Development", "Websites, stores, ERP and integrations."],
  ["AI", "Chatbots, automation and the checks around them."],
];


export const faqs = [
  ["What does dotindot do?", "Four things that belong together: marketing and content that bring customers, websites and online stores where they enquire or buy, AI chatbots and automation that answer every enquiry, and ERP and business software for the work behind it. You can take one service or all of them."],
  ["What does “AI-first” mean?", "For every task we ask first what AI can do well and what has to stay with a person. AI drafts, answers, checks and reports, so work moves faster and costs less. People plan, approve and answer for the result. It also means that we build AI for our clients: chatbots, assistants and automation."],
  ["Can you build a chatbot for our business?", "Yes. We build assistants for WhatsApp, Instagram, websites and customer logins. They answer from information you approve, in your customers' language, and hand over to your team. The first version takes about three weeks."],
  ["What can be automated in our company?", "Usually follow-ups, reminders, reports and data entry from invoices and forms. In the free audit we look for the tasks that cost the most hours, and tell you where automation pays off and where it doesn't."],
  ["How long have you been working?", "Since 2020. We have built business systems, websites and online stores for companies in electrical contracting, solar power, trade, property, manufacturing and fashion."],
  ["Which clients have you worked for?", "We don't publish the names of our clients, and we would treat yours the same way. In a call we show you comparable solutions with sample data, so that you can judge the work itself."],
  ["Do we have to take everything from you?", "No. Most of our services can be taken on their own. We also work with the website, software or team that you already have."],
  ["How much does it cost?", "Every engagement gets a fixed quotation after a free audit. Marketing is billed monthly. Websites, stores, software and brand identities are priced by scope. We never take a percentage of your advertising budget."],
  ["Do we have to sign a long contract?", "No. Monthly services run from month to month with 30 days' notice. Projects have a fixed scope, price and timeline."],
  ["How do we know that it's working?", "Your client login shows where enquiries come from, what they cost and how each project is going. Once a month we go through the figures together."],
  ["Where are you based?", "In India. We work over video calls, WhatsApp and the client login, and we travel when a project needs it."],
  ["Which time zones do you cover?", "Our day overlaps with Europe, the Gulf and Asia-Pacific. For the Americas we hold calls early or late in the day."],
  ["Which currencies do you invoice in?", "INR, USD, GBP, EUR, CAD, AED, SGD, THB, JPY or AUD. The quotation comes in the same currency."],
];

// Solutions start from solutions.json; once the Website editor is used they are managed there. The example screens are in screens.mjs, found by web address.
export const solutions = JSON.parse(readFileSync(new URL("./solutions.json", import.meta.url), "utf8"));

// Articles live in insights.json (body in simple Markdown: ## headings, - lists, 1. lists, **bold**, [links](url)).
// Once the app's Website editor is used, articles are managed there and this file is only the starting point.
const _ins = JSON.parse(readFileSync(new URL("./insights.json", import.meta.url), "utf8"));
const _words = (t) => String(t).split(/\s+/).filter(Boolean).length;
export const insights = _ins.map((a) => ({ minutes: Math.max(1, Math.round(_words(a.body) / 220)), ...a }));

// the roles that were on the careers page before HR → Hiring; used only until the app publishes its own job list
export const careers = JSON.parse(readFileSync(new URL("./careers.json", import.meta.url), "utf8")).map((r) => ({ ...r, place: `${r.location}, full-time`, text: r.summary }));

export const tools = ["Claude", "ChatGPT", "Gemini", "n8n", "WhatsApp Business", "Midjourney", "Kling", "ElevenLabs", "Meta Ads", "Google Ads", "GA4", "LinkedIn Ads", "TikTok Ads", "YouTube", "Search Console", "Shopify", "WooCommerce", "Amazon Seller Central", "Flipkart Seller Hub", "Razorpay", "WordPress", "React", "Python", "Canva", "Figma", "Looker Studio"];

// ---------- SEO titles per service (title tag only; the page H1 stays short) ----------
export const seoTitles = {
  "performance-ads": "Performance marketing: Google, Meta, YouTube and LinkedIn ads",
  "social-content": "Social media management: strategy, content and community",
  "seo-ai-search": "SEO and AI search optimisation: Google, Maps, ChatGPT and Gemini",
  "influencer-marketing": "Influencer marketing: creator campaigns, contracts and results",
  "ecommerce-management": "E-commerce management: Shopify, WooCommerce, Amazon, Flipkart, Meesho",
  "websites-apps": "Website design and development: company websites and web applications",
  "custom-software": "ERP and custom software development: CRM, portals and dashboards",
  "ai-chatbots": "AI chatbots for WhatsApp, Instagram and websites",
  "ai-automation": "AI automation for sales, accounts and operations",
  "branding-design": "Branding and design: identity, logo, packaging and print",
  "video-production": "Video production: corporate films, product videos and advertisements",
};

// ---------- markets (international SEO; facts only, no invented clients) ----------
export const markets = [
  { slug: "united-kingdom", name: "the UK", country: "United Kingdom", code: "GB", city: "London", tz: "Europe/London", cur: "GBP",
    overlap: "India is 4½–5½ hours ahead of the UK. Your morning is our afternoon, so we overlap every working day. Work you approve in the afternoon can be ready the next morning.",
    platforms: "Google and Meta for demand, LinkedIn for B2B pipeline, TikTok and YouTube Shorts for reach with under-35s.",
    rules: "UK GDPR and PECR: consent-first tracking, cookie banners that comply, and audiences built on first-party data.",
    search: "Google leads UK search, and AI Overviews now sit above the results for many commercial questions. Being the cited source matters as much as ranking.",
    faq: [["Do you invoice in pounds?", "Yes. Quotations and invoices in GBP, paid by bank transfer or card."],
      ["How do calls work across time zones?", "We schedule in UK working hours: a weekly call in your morning, and updates on WhatsApp or Slack."],
      ["Will our ads and content sound British?", "Yes. We write in British English for UK brands and localise offers, spelling, prices and references for the market."]] },
  { slug: "germany", name: "Germany", country: "Germany", code: "DE", city: "Berlin", tz: "Europe/Berlin", cur: "EUR",
    overlap: "India is 3½–4½ hours ahead of Germany. We start before you do, so drafts and reports are ready when your day begins, and we share your whole morning and lunch.",
    platforms: "Google and Meta for demand, LinkedIn for B2B pipeline, YouTube and TikTok for reach, and Amazon when your buyers shop there.",
    rules: "GDPR, consent-first cookies under the TDDDG, an Impressum on every website and tracking built on first-party data.",
    search: "Google leads German search, buyers compare carefully and trust detail. Clear, factual pages with proper structure are what both Google and AI assistants quote.",
    faq: [["Do you invoice in euros?", "Yes. Quotations and invoices in EUR, paid by bank transfer or card."],
      ["Can you run campaigns in German?", "Yes. We localise campaigns into German, and every line is checked by a native speaker before it goes live."],
      ["Is your tracking GDPR-compliant?", "Yes. Consent mode, server-side tracking and cookie banners set up to German standards, so that you can measure results and stay compliant."]] },
  { slug: "netherlands", name: "the Netherlands", country: "Netherlands", code: "NL", city: "Amsterdam", tz: "Europe/Amsterdam", cur: "EUR",
    overlap: "India is 3½–4½ hours ahead of Amsterdam: we overlap from the start of your day to mid-afternoon, every working day.",
    platforms: "Google, Meta, LinkedIn (one of Europe's most active B2B audiences), TikTok and YouTube, plus bol.com for retail brands.",
    rules: "GDPR and Dutch cookie rules: consent before tracking, honest banners and audiences built on first-party data.",
    search: "Dutch buyers search in Dutch and English and use AI assistants early in their research. We build pages that rank and get cited in both languages.",
    faq: [["Do you invoice in euros?", "Yes. Quotations and invoices in EUR."],
      ["Dutch or English campaigns?", "Both. We test Dutch and English creative side by side, and Dutch copy is checked by a native speaker before it goes live."],
      ["Can you support an Amsterdam team in person?", "Most of the work runs on video calls, a shared dashboard and Slack or WhatsApp. For launches and workshops we can plan a visit."]] },
  { slug: "united-states", name: "the US", country: "United States", code: "US", city: "New York", tz: "America/New_York", cur: "USD",
    overlap: "We're 9½–10½ hours ahead of the East Coast and 12½–13½ ahead of the West. We take calls in your morning or evening, and the work continues overnight.",
    platforms: "Google, Meta, YouTube, LinkedIn and TikTok, plus Reddit and Amazon when your buyers are there.",
    rules: "CAN-SPAM for email, TCPA for SMS, and state privacy laws such as California's CCPA/CPRA: opt-ins and suppression lists done properly.",
    search: "US buyers increasingly start with ChatGPT, Perplexity and Google's AI Mode. We optimise to be named in those answers, not just listed on page one.",
    faq: [["Do you invoice in dollars?", "Yes. USD quotations and invoices, paid by bank transfer or card."],
      ["Can you work US hours?", "We overlap with your early morning and late evening every day, and we'll schedule calls inside your working hours. Urgent changes get picked up the same day."],
      ["Why work with a company in India?", "Skilled people who work with AI every day, reasonable costs, and the tools and reporting you would expect from an agency in your own city."]] },
  { slug: "canada", name: "Canada", country: "Canada", code: "CA", city: "Toronto", tz: "America/Toronto", cur: "CAD",
    overlap: "We're 9½–10½ hours ahead of Toronto and 12½–13½ ahead of Vancouver. Calls take place in your morning or late afternoon, and the work continues overnight.",
    platforms: "Google, Meta, YouTube, LinkedIn and TikTok, with French-language campaigns for Quebec.",
    rules: "CASL for email and SMS consent, PIPEDA for personal data and Quebec's Law 25, with French where the Charter of the French Language requires it.",
    search: "English and French search, and fast-growing use of AI assistants for comparisons. Bilingual, well-structured pages win both.",
    faq: [["Do you invoice in Canadian dollars?", "Yes. CAD quotations and invoices, paid by bank transfer or card."],
      ["Can you run campaigns in French for Quebec?", "Yes. French creative and landing pages, checked by a native speaker, with Quebec's language and privacy rules built in."],
      ["Is your email marketing CASL-compliant?", "Yes. Express consent, clear sender identity and a working unsubscribe on every message."]] },
  { slug: "uae", name: "the UAE", country: "United Arab Emirates", code: "AE", city: "Dubai", tz: "Asia/Dubai", cur: "AED",
    overlap: "We're 1½ hours ahead of Dubai, so we share almost the whole working day.",
    platforms: "Instagram, Snapchat, TikTok, Google and YouTube, and WhatsApp, because that is where customers reply.",
    rules: "Opt-in WhatsApp and SMS marketing and PDPL-aware data handling, with Arabic and English creative where it matters.",
    search: "Bilingual search behaviour (Arabic and English) and fast-growing AI assistant use mean pages need to be clear, structured and quotable in both languages.",
    faq: [["Do you invoice in dirhams?", "Yes. Quotations and invoices in AED."],
      ["Can you run Arabic campaigns?", "Yes. We plan bilingual campaigns and have Arabic copy written and checked by native speakers before anything goes live."],
      ["Do you set up WhatsApp automation?", "Yes. WhatsApp Business API agents that answer, qualify and book in English and Arabic, then hand over to your team."]] },
  { slug: "singapore", name: "Singapore", country: "Singapore", code: "SG", city: "Singapore", tz: "Asia/Singapore", cur: "SGD",
    overlap: "Singapore is 2½ hours ahead of us, so we share most of your working day.",
    platforms: "Google, Meta, LinkedIn for regional B2B, TikTok and YouTube, often planned across Southeast Asia.",
    rules: "PDPA-compliant data collection and respect for the Do Not Call registry on every campaign.",
    search: "A small, competitive market where the same buyers research on Google, LinkedIn and AI assistants. Clear, authoritative pages win.",
    faq: [["Do you invoice in SGD?", "Yes, in Singapore dollars."],
      ["Can you run regional campaigns across Southeast Asia?", "Yes. We plan and report by country, so you can see what Malaysia, Indonesia or the Philippines return separately."],
      ["Do you work with B2B tech companies?", "Yes. LinkedIn, content, SEO and AI search are a good fit for B2B and SaaS brands."]] },
  { slug: "thailand", name: "Thailand", country: "Thailand", code: "TH", city: "Bangkok", tz: "Asia/Bangkok", cur: "THB",
    overlap: "Bangkok is just 1½ hours ahead of us, so we share almost your entire working day.",
    platforms: "LINE Official Accounts and LINE Ads, Facebook, Instagram, TikTok and YouTube, plus Shopee and Lazada for e-commerce brands.",
    rules: "Thailand's Personal Data Protection Act (PDPA): consent before marketing messages and careful handling of customer data.",
    search: "Google dominates Thai search, much of it in Thai and on mobile. Pages need to be fast, local and clear in Thai as well as English.",
    faq: [["Do you invoice in baht?", "Yes. Quotations and invoices in THB."],
      ["Can you create content in Thai?", "Yes. We localise campaigns into Thai, and every line is checked by a native speaker before it goes live."],
      ["Do you work with LINE?", "Yes. LINE Official Account setup, broadcasts, chat automation and LINE Ads, connected to your CRM."]] },
  { slug: "japan", name: "Japan", country: "Japan", code: "JP", city: "Tokyo", tz: "Asia/Tokyo", cur: "JPY",
    overlap: "Tokyo is 3½ hours ahead of us: we overlap from your late morning to the end of your day.",
    platforms: "Google and Yahoo! JAPAN search ads, LINE, X, Instagram, YouTube and TikTok. X matters more in Japan than almost anywhere else.",
    rules: "The APPI for personal data, and Japan's rules on stealth marketing: every sponsored post and influencer collaboration clearly labelled.",
    search: "Google and Yahoo! JAPAN lead search. Japanese buyers research thoroughly, so detailed, trustworthy pages in natural Japanese are what rank and get cited.",
    faq: [["Do you invoice in yen?", "Yes. Quotations and invoices in JPY."],
      ["Can you create content in Japanese?", "Yes. Japanese copy is localised for the market, not machine-translated, and checked by a native speaker before it goes live."],
      ["Do you run influencer campaigns in Japan?", "Yes, with every collaboration disclosed as advertising, as Japanese law requires."]] },
  { slug: "australia", name: "Australia", country: "Australia", code: "AU", city: "Sydney", tz: "Australia/Sydney", cur: "AUD",
    overlap: "Sydney is 4½–5½ hours ahead of India: we overlap from your lunch to the end of your day, and what you send us in the afternoon can be ready the next morning.",
    platforms: "Google, Meta, TikTok, LinkedIn and YouTube, with strong local SEO for service businesses.",
    rules: "Privacy Act 1988 and the Spam Act 2003: proper consent, clear sender identity and an unsubscribe that works.",
    search: "Australians lean heavily on Google Maps and reviews for local services, and on AI assistants for comparisons. We work on both.",
    faq: [["Do you invoice in AUD?", "Yes, in Australian dollars."],
      ["Can you handle local SEO for multiple locations?", "Yes. Google Business Profiles, location pages, reviews and citations for each location."],
      ["How do we meet?", "Video calls in your working hours, a shared dashboard, and WhatsApp or Slack for day-to-day."]] },
  { slug: "india", name: "India", country: "India", code: "IN", city: "Chennai", tz: "Asia/Kolkata", cur: "INR",
    overlap: "The same time zone and working day, with a shared WhatsApp group if you want one.",
    platforms: "Instagram, YouTube, Google, Meta and WhatsApp, with creative in English, Tamil, Hindi and other regional languages.",
    rules: "Consent and data handling designed for India's Digital Personal Data Protection Act, 2023.",
    search: "Mobile-first, vernacular and voice-heavy search, plus fast-growing use of AI assistants. Pages need to be quick, clear and local.",
    faq: [["Do you invoice in rupees with GST?", "Yes. GST invoices in INR, with UPI or bank transfer."],
      ["Can we meet in person?", "Yes, for projects that need it. Most of the work runs on video calls, WhatsApp and a shared dashboard."],
      ["Do you run regional-language campaigns?", "Yes. Tamil, Hindi and other languages for ads, reels and landing pages."]] },
];

// ---------- marketing health check ----------
export const quiz = [
  { q: "How fast does your website load on a phone?", a: [["Under 2 seconds", 3], ["2–5 seconds", 1], ["Over 5 seconds", 0]], fix: "Speed up your website: every second of waiting costs enquiries." },
  { q: "Ask ChatGPT for the best in your field. Are you named?", a: [["Yes", 3], ["Not sure", 1], ["No", 0]], fix: "Get cited by AI assistants (AI search optimisation)." },
  { q: "How often do you post on social media?", a: [["Weekly or more", 3], ["Occasionally", 1], ["Rarely or never", 0]], fix: "Set up a content calendar with a fixed weekly rhythm." },
  { q: "Do you know what one lead costs you?", a: [["Precisely", 3], ["Roughly", 1], ["We don't track it", 0]], fix: "Set up tracking so every lead has a known cost." },
  { q: "How fast do you reply to a new enquiry?", a: [["Under 5 minutes", 3], ["Same day", 1], ["A day or more", 0]], fix: "Answer every enquiry within seconds with an AI assistant." },
  { q: "Do people recognise your brand at a glance?", a: [["Instantly", 3], ["Somewhat", 1], ["Not yet", 0]], fix: "Make your brand consistent, so that people recognise it at a glance." },
];
