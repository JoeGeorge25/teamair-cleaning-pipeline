# cleaning-pipeline

A Claude Code plugin that runs the full client lifecycle for **commercial cleaning contractors**, with one subagent per stage and GoHighLevel as the CRM.

```
prospect ──▶ outreach ──▶ (you: contact, walkthrough) ──▶ estimate ──▶ proposal ──▶ (you: win) ──▶ onboard ──▶ operate
 Apollo.io     drafts                                       calculator    bid/RFP                     SOW, contract,   schedules, QA,
 + scoring     only                                                                                   checklists       complaints
        └──────────────── every stage syncs a GoHighLevel contact, opportunity stage, notes and tasks ────────────────┘
```

## Components

| Type | Name | Purpose |
|---|---|---|
| Command (skill) | `/cleaning-pipeline <stage> [args]` | Orchestrator: checks prerequisites, delegates to the stage agent, reports next steps |
| Skill | `commercial-cleaning-ops` | Shared knowledge: production rates, pricing model, facility specs, QA scoring, ICP, GHL data model |
| Agent | `lead-prospector` | Finds and scores facilities and buyers in Apollo.io; logs A/B leads in GHL |
| Agent | `outreach-writer` | Drafts 4-email sequence, call script, LinkedIn and voicemail; never sends |
| Agent | `cleaning-estimator` | Walkthrough → hours → price via `scripts/estimate.py`; Essential/Recommended/Premium options |
| Agent | `proposal-writer` | Client-ready proposal or RFP response from the estimate |
| Agent | `onboarding-coordinator` | Scope of work, contract draft, site checklists, kickoff plan |
| Agent | `operations-manager` | Crew schedules, inspection scoring, complaint handling, hours vs budget |
| Hook | `PreToolUse` guard | Asks you before any Apollo/GHL action that sends, enrolls, publishes posts, triggers workflows, deletes, or spends Apollo credits |
| MCP | `ghl` | HighLevel's official MCP server |
| Script | `scripts/estimate.py` | Deterministic estimate calculator (no dependencies) |

## Prerequisites

1. **Claude Code** with this plugin installed.
2. **Apollo.io** connected as a Claude connector (claude.ai → Settings → Connectors). Searches are free; enrichment spends credits and the plugin asks first.
3. **GoHighLevel** Private Integration Token (location-scoped, so no Location ID is needed):
   - In the GHL sub-account: Settings → Private Integrations → create a token with scopes for contacts (view/edit), opportunities (view/edit), locations (view) and conversations (view).
   - Export it before starting Claude Code (in Claude Code cloud sessions, save it as a network secret for `services.leadconnectorhq.com` instead):
     ```bash
     export GHL_PIT_TOKEN="pit-..."
     ```
   - In GHL, create a pipeline named **Commercial Cleaning** with stages: New Lead, Outreach Drafted, Contacted, Walkthrough Scheduled, Estimating, Proposal Sent, Won, Onboarding, Active Account, Lost.
   - In GHL, create a workflow: **Trigger** Contact Tag Added = `cleaning-lead` → **Action** Create/Update Opportunity in "Commercial Cleaning", stage "New Lead". HighLevel's MCP server cannot create opportunities, notes or tasks, so the plugin tags contacts, moves opportunities the workflow created, and keeps its activity log and next actions in `pipeline/activity.md` and `pipeline/next-actions.md`.
   Without GHL the pipeline still works with local files only.
4. **Python 3** for the estimate calculator and hook.

## Install

```bash
claude --plugin-dir /path/to/cleaning-pipeline
```

Or add the repo to a marketplace and run `claude plugin install cleaning-pipeline@<marketplace>`.

## Usage

```
/cleaning-pipeline setup
/cleaning-pipeline prospect medical and dental offices within 20 miles, 10 leads
/cleaning-pipeline outreach riverside-dental
/cleaning-pipeline estimate example-office-park 22k sq ft office, 2 floors, carpet, 24 restroom fixtures, 5 nights/week
/cleaning-pipeline proposal example-office-park
/cleaning-pipeline onboard example-office-park recommended 2027-03-01
/cleaning-pipeline operate example-office-park inspection restrooms 2F dusty partitions, rest fine
/cleaning-pipeline status
```

Moves that belong to you (Contacted, Walkthrough Scheduled, Won, Lost) happen only when you say so, e.g. "Riverside Dental booked a walkthrough for Tuesday".

## Settings

`setup` creates `.claude/cleaning-pipeline.local.md` from `examples/cleaning-pipeline.local.md`: company details, service area, wage, burden, overhead, target margin, segments, and proof points. Agents only use proof points listed there. The file is git-ignored.

## Files the pipeline writes

```
pipeline/
├── activity.md
├── next-actions.md
├── leads/<slug>.md
├── outreach/<slug>.md
├── estimates/<slug>[-option].json
├── proposals/<slug>.md
├── clients/<slug>/{scope-of-work,contract-draft,checklists,kickoff}.md
└── operations/<slug>/{schedule,issues}.md, inspections/<date>.md
```

## Estimate calculator

```bash
python3 scripts/estimate.py examples/walkthrough-example.json
python3 scripts/estimate.py examples/walkthrough-example.json --json
```

Price = cost ÷ (1 − margin), where cost = hours × wage × (1 + burden) × (1 + supplies + equipment) × (1 + overhead).

## Safety

- Draft-only: outreach, proposals and client messages are written to files for you to send.
- Contract drafts are not legal advice; have an attorney review them.
- Production rates and price ranges are industry starting points; replace them with your own measured rates in settings.
- No alarm codes or passwords are stored anywhere.

## Privacy

The plugin itself collects nothing. Lead and client data goes only to services you connect: Apollo.io ([privacy policy](https://www.apollo.io/privacy-policy)) and HighLevel ([privacy policy](https://www.gohighlevel.com/privacy-policy)). Local working files stay in your project's `pipeline/` folder.
