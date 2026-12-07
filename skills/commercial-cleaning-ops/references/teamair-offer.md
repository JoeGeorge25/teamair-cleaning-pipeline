# TeamAir AI Offer, Pricing and Sales Playbook

Used when settings say `market: cleaning-contractors`: TeamAir AI sells this pipeline, as a done-for-you service, to independent US commercial cleaning contractors. Every claim in outreach and proposals must come from this file or settings. TeamAir AI has **no case studies yet**: never claim clients, results or testimonials until they are added to settings.

## What the client gets (all built and deliverable today)

| Module | What it does for a cleaning contractor | Built from |
|---|---|---|
| **Contract-finding engine** | Finds facilities in their service area that fit their ideal account (offices, medical, schools, warehouses, property managers), scores them, finds the decision-maker | lead-prospector + Apollo |
| **Verified outreach** | Personalised cold email written per prospect, checked for deliverability, invented facts and anti-spam law before anything is sent; sent from separate warmed domains so their main email is protected | outreach-writer, send-verifier, Smartlead |
| **Reply handling** | Every reply sorted (interested, not now, referral, opt-out) within a day; interested prospects flagged for a walkthrough; opt-outs suppressed automatically | sync stage |
| **CRM pipeline** | GoHighLevel pipeline from New Lead to Active Account, with stage history and daily report | GHL |
| **Bid estimator** | Walkthrough notes → labor hours → price with their wage, burden, overhead and margin; three-option bids | cleaning-estimator + estimate.py |
| **Proposal generator** | Client-ready proposals and RFP responses from the estimate | proposal-writer |
| **Onboarding pack** | Scope of work, service agreement draft, crew checklists, kickoff plan for every new account | onboarding-coordinator |
| **Operations toolkit** | Crew schedules, scored QA inspections, complaint workflow, hours-vs-budget alerts | operations-manager |

## Pricing (done-for-you)

Competitive anchors (2026 list prices, third-party sources): janitorial appointment setting $80–$135 per appointment or ~$910/month for 7 appointments; full outbound agencies $1,000–$9,250/month; bid software $79–$159/month; janitorial operations software from $17/location to $1,000+/month; AI automation agencies $1,500–$8,000 setup plus $500–$4,000/month.

### Tiers

| | **Contract Engine** | **Full Lifecycle** |
|---|---|---|
| Who | Contractors who mainly need more contracts | Contractors who also want bidding, onboarding and QA systematised |
| Includes | Contract-finding engine, verified outreach (2 sending inboxes, up to 15 new prospects/weekday), reply handling, GHL pipeline, bid estimator, proposal generator, monthly report | Everything in Contract Engine, plus onboarding pack, operations toolkit, 4 sending inboxes (up to 30 prospects/weekday), monthly strategy call |
| Setup fee | **$1,497** | **$2,497** |
| Monthly | **$997** | **$1,697** |
| Term | Month-to-month after a 3-month start | Month-to-month after a 3-month start |

### Founding-client offer (first 5 Dallas clients; use while there are no case studies)
- Contract Engine at **$697/month for the first 3 months**, then $997.
- Setup **$497** (two-thirds off) in exchange for a testimonial and permission to publish results.
- **Guarantee:** if we have not booked at least **3 qualified walkthroughs in the first 90 days**, month 4 is free and we keep working.

### Performance option (for skeptics)
$497/month plus **$150 per walkthrough that actually happens**, setup $997. Below agency per-appointment rates after their markup, and the client keeps the system.

### Unit economics (per client per month, estimates)
| Cost | Contract Engine | Full Lifecycle |
|---|---|---|
| Smartlead Base | $39 | $39 |
| Apollo seat share | $35–65 | $65 |
| GoHighLevel sub-account share | $30–50 | $30–50 |
| Domains + Zoho inboxes | $7 | $12 |
| AI usage | $40 | $60 |
| Delivery labor (QA, reply review, report; ~4 h / ~7 h at $40) | $160 | $280 |
| **Total** | **≈ $310–360** | **≈ $460–510** |
| **Gross margin** | **≈ 64–69%** at $997 | **≈ 70–73%** at $1,697 |

Founding price $697 still clears ≈ 48–55%. Setup fees cover ≈ 8–12 hours of build (domains, inboxes, warm-up, GHL, templates, estimator rates).

### Value framing (use in calls, not as a promise)
One 22,000 sq ft office cleaned 5 nights a week bills about $6,000/month (≈ $72,000/year) in the estimator's example. One new account covers a year of Contract Engine several times over.

## Cold email to contractors

**Ideal recipient:** owner, founder, president, CEO, general manager, operations or sales/business-development lead at an independent commercial cleaning or janitorial company, 5–100 employees, in the target metro (start: Dallas–Fort Worth). Exclude franchise brands and franchisees (see `prospecting-icp.md`).

**Angles by trigger**
- Hiring a salesperson, estimator or account manager → "before you add a $60k salary, let a system find and warm the accounts first".
- Few Google reviews, thin website, no recent posts → growth through outbound rather than waiting on referrals.
- Commercial-only or medical/school niche on their site → map of facilities in exactly that niche.
- Recently founded (2–8 years) and growing → systemise bidding and onboarding before the next 10 accounts.

**Offer in email 1 (interest CTA, no meeting ask):** a free **Dallas Contract Map**: 25 facilities in their area that match the accounts they already serve, with the decision-maker's title, plus one sample priced bid built with their kind of building. CTA: "Want me to send yours over?" Lower friction than asking for a call, and it proves the system works without case studies.

**Sequence:** email 1 offer; email 2 (day 3) one-line bump with a specific facility type from their site; email 3 (day 7) the bidding angle (price a building in minutes); email 4 (day 14) break-up: "should I close your file?".

## Reply-to-close playbook

| Reply | Action (drafted by the pipeline; a person sends) | Target time |
|---|---|---|
| "Yes / send it / sure" | Generate their Contract Map (`/cleaning-pipeline contract-map <slug>`), reply with it and the booking link for a 20-minute walkthrough of how it was built | Map within 4 business hours; reply same day |
| Asks price | Give the range honestly ("from $997/month done-for-you, founding clients less"), then offer the map and call | Same day |
| "How does it work?" | 3 sentences + map offer + booking link | Same day |
| Not now | Ask permission to send the map anyway; follow up in 60 days | — |
| Referral to someone else | Thank, ask for intro, add referred person as a lead | Same day |
| Opt-out | Suppress, no reply needed | Within 1 day |

**20-minute call agenda:** 1) their map: 3 best-fit facilities and why (3 min); 2) live demo: price one of their real buildings with the estimator (5 min); 3) show the GHL pipeline and a daily report (3 min); 4) questions: current lead sources, close rate, average contract value, capacity for new accounts (5 min); 5) founding offer and guarantee, send proposal and payment link before hanging up if they say yes (4 min).

**After the call:** proposal (service mode) the same day; follow-ups day 1, 3 and 7; no-shows get two reschedule emails (same day, day 2).

**Objections**
- *"We get work from referrals."* → Referrals are great and unpredictable; this adds a steady second channel without touching referral relationships.
- *"We tried lead gen and got junk."* → Every prospect is verified and matched to accounts like the ones you already clean; you see the list before anything is sent.
- *"AI emails are spammy."* → Sent from separate warmed domains at low volume, each email written from facts about that facility, and checked against anti-spam law before it goes out.
- *"Too expensive."* → One small office account at $1,500/month pays for it; the guarantee covers the first 90 days.
- *"I'm not technical."* → Done-for-you: you get a daily report and booked walkthroughs; the only habit is replying to interested prospects.

## Funnel expectations (planning numbers, not promises)
Cold B2B email to small-business owners typically sees 2–5% replies and 0.5–2% positive replies. At 10 prospects/day (~200/month), and fewer once CASL holds unpublished addresses, expect roughly 1–3 interested replies a month; calls to held leads add more. Raising to 25/day with 2–3 inboxes is the main lever.
