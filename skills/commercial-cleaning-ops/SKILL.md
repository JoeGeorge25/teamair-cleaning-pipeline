---
name: commercial-cleaning-ops
description: This skill should be used when working on commercial cleaning or janitorial contracting tasks, such as "estimate a cleaning job", "price a janitorial bid", "production rates for office cleaning", "how many hours to clean", "scope of work for a medical office", "cleaning checklist", "QA inspection score", "find businesses that need commercial cleaning", "ideal client for a janitorial company", or "log this lead in GoHighLevel". It holds the shared industry knowledge (production rates, pricing model, facility specs, inspection scoring, ICP and the GoHighLevel data model) used by the cleaning-pipeline agents.
version: 0.1.0
---

# Commercial Cleaning Operations Knowledge

Shared reference for every stage of the cleaning-pipeline: prospecting, outreach, estimating, bidding, onboarding and operations. Load the reference file that matches the task instead of reasoning from general knowledge.

## Company profile comes first

Read `.claude/cleaning-pipeline.local.md` in the project before any stage. It holds the contractor's name, service area, wage and burden rates, overhead, target margin, services offered, ideal client profile and GoHighLevel pipeline/stage names. If the file is missing, stop and run `/cleaning-pipeline setup` (template: `${CLAUDE_PLUGIN_ROOT}/examples/cleaning-pipeline.local.md`). Never invent the company's rates: ask for missing values.

## Reference files

| Task | Read |
|---|---|
| Hours, production rates, frequencies | `references/production-rates.md` |
| Cost build-up, margin, monthly price, periodic work, bid checks | `references/pricing-model.md` |
| What each facility type needs (office, medical, school, warehouse, retail, gym, church, property management) | `references/facility-specs.md` |
| Inspection scoring, complaint handling, crew scheduling | `references/qa-and-operations.md` |
| Ideal client profile, Apollo.io search filters, lead scoring | `references/prospecting-icp.md` |
| Email law: CASL consent evidence, CAN-SPAM, unsubscribe handling | `references/compliance.md` |
| GoHighLevel tools, contacts, opportunities, stages, workflow setup | `references/ghl-data-model.md` |
| TeamAir AI offer, tiers (Starter / Contract Engine / Full Lifecycle), pricing, sales playbook | `references/teamair-offer.md` |
| TeamAir AI service proposal layout | `references/teamair-proposal-template.md` |
| Sending domains for clients: cold domains, naming, DNS, warm-up, GHL sending domain | `references/domain-plan.md` |

## Core rules

1. **Do the math with the calculator.** Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/estimate.py <walkthrough.json>` for every estimate; never compute prices by hand. The input format is documented at the top of the script and shown in `${CLAUDE_PLUGIN_ROOT}/examples/walkthrough-example.json`.
2. **Margin is on price, not cost.** Price = cost / (1 − margin). A 20% margin is a 25% markup.
3. **Production rates are starting points.** State which rate was used for each area and why (floor type, density, clutter, security, access). Adjust for the walkthrough, never for the client's budget.
4. **Draft, don't send.** Outreach, proposals and contracts are drafts for a person to review. Never send email or SMS, enroll contacts in sequences, or e-sign anything.
5. **Contracts need a lawyer.** Contract text is a draft based on common terms, not legal advice. Say so in the document.
6. **Compliance by facility.** Medical: OSHA Bloodborne Pathogens, EPA-registered disinfectants with stated dwell times, color-coded microfiber. Schools: green-certified chemicals where required, background checks. Food areas: food-contact-safe sanitizers. Flag these in scope and checklists.
7. **GoHighLevel is the system of record.** Every lead, bid, client and inspection is reflected in GHL (contact, tags, opportunity stage and value). HighLevel's MCP server has no notes or tasks tools, so the activity log and next actions live in `pipeline/activity.md` and `pipeline/next-actions.md`, and full documents in the local `pipeline/` folder.

## Local working files

```
pipeline/
├── activity.md                       # dated log of every stage event
├── next-actions.md                   # checkbox list of human next steps
├── leads/<company-slug>.md          # research, score, contacts, GHL ids
├── outreach/<company-slug>.md       # email sequence, call script, LinkedIn notes
├── estimates/<company-slug>.json    # walkthrough input to estimate.py
├── proposals/<company-slug>.md      # bid / proposal
├── clients/<company-slug>/          # scope-of-work.md, contract-draft.md, checklists.md, kickoff.md
└── operations/<company-slug>/       # schedule.md, inspections/<date>.md, issues.md
```

Use the company's name in kebab-case as `<company-slug>`. Create folders as needed.
