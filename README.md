# cleaning-pipeline

Two markets, chosen by `market` in settings:
- **`facilities`**: a commercial cleaning contractor uses the pipeline to win cleaning accounts.
- **`cleaning-contractors`**: TeamAir AI uses it to sell this pipeline, done-for-you, to independent cleaning contractors (offer, pricing and sales playbook in `skills/commercial-cleaning-ops/references/teamair-offer.md`), and deploys it for each client in `facilities` mode.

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
| Agent | `send-verifier` | Pre-send checks: email status, do-not-contact, invented facts, proof points, CAN-SPAM, placeholders |
| Script | `scripts/build_smartlead_csv.py` | Builds the daily Smartlead import CSV from verified leads only |
| Hook | `PreToolUse` guard | Asks you before any Apollo/GHL action that sends, enrolls, publishes posts, triggers workflows, deletes, or spends Apollo credits |
| MCP | `ghl` | HighLevel's official MCP server |
| Script | `scripts/estimate.py` | Deterministic estimate calculator (no dependencies) |

## Prerequisites

1. **Claude Code** with this plugin installed.
2. **Apollo.io** connected as a Claude connector (claude.ai → Settings → Connectors). Searches are free; enrichment spends credits and the plugin asks first.
3. **GoHighLevel** Private Integration Token (plus the sub-account's Location ID, from Settings → Business Profile, saved as `ghl_location_id` in settings):
   - In the GHL sub-account: Settings → Private Integrations → create a token with scopes for contacts (view/edit), opportunities (view/edit), locations (view) and conversations (view).
   - Export it before starting Claude Code (in Claude Code cloud sessions, save it as a network secret for `services.leadconnectorhq.com` instead):
     ```bash
     export GHL_PIT_TOKEN="pit-..."
     ```
   - In GHL, create a pipeline named **Commercial Cleaning** with stages: New Lead, Outreach Drafted, Contacted, Walkthrough Scheduled, Estimating, Proposal Sent, Won, Onboarding, Active Account, Lost.
   - No GHL workflow is needed. HighLevel's MCP server cannot create opportunities, notes or tasks, so `scripts/ghl_opportunity.py` creates opportunities through the REST API with the same token (it sends `GHL_PIT_TOKEN`), and the plugin keeps its activity log and next actions in `pipeline/activity.md` and `pipeline/next-actions.md`.
   Without GHL the pipeline still works with local files only.
4. **Python 3** for the estimate calculator and hook.

## Install

```bash
claude --plugin-dir /path/to/cleaning-pipeline
```

Or add the repo to a marketplace and run `claude plugin install cleaning-pipeline@<marketplace>`.

## Daily automation (Smartlead Base)

Each weekday the `daily` stage runs unattended:

```
sync replies (Zoho via Zapier) → prospect 10 leads (Apollo company search, then owners and published emails from company websites; or capped Apollo enrichment with `owner_source: apollo`) → write per-lead copy
→ verify → build Smartlead CSV → save to Google Drive → update GHL → report
```

**Your part, about 2 minutes a day:** upload the CSV to the Smartlead campaign (tick *verify emails* on import, which uses Smartlead's included verification credits), then run `/cleaning-pipeline uploaded`. The upload is the approval: nothing reaches a prospect before it.

### One-time setup

1. **Settings:** run `/cleaning-pipeline setup`. Fill in `mailing_address` (required by CASL and CAN-SPAM), `compliance`, `sending_email`, rates, and the automation block (`daily_lead_cap`, `auto_enrich`, `monthly_enrich_budget`, `target_segments_rotation`).
2. **Smartlead (Base plan):**
   - Email Accounts → add your warmed Zoho inbox via SMTP/IMAP (`smtppro.zoho.com:465` SSL, `imappro.zoho.com:993` SSL, Zoho app-specific password). Keep warm-up on.
   - Create the campaign named in `smartlead_campaign`. Paste the 4 steps from `pipeline/outreach/smartlead-campaign-template.md` (setup writes it). Step 1 subject: `{{subject_line}}`.
   - Campaign settings: stop on reply, plain text, no open/click tracking, sending window on weekdays during business hours, max 30–40 new leads a day per inbox.
   - When importing each CSV, map the extra columns (`subject_line`, `opener`, `pain_point`, `cta`, `title`, `segment`) as custom fields.
3. **GoHighLevel:** the pipeline described under Prerequisites (opportunities are created by `scripts/ghl_opportunity.py`).
4. **Zapier (reply detection):** in Zapier MCP, enable the **Zoho Mail** read/search actions and connect your Zoho account. The `sync` step reads replies only; the hook asks before any Zapier action that could send.
5. **Google Drive (optional):** daily CSVs are saved to `outbox_drive_folder`. Leave it blank to use `pipeline/outbox/` only.
6. **Schedule:** create a weekday scheduled Claude task that opens this project and runs `/cleaning-pipeline daily`, with the Apollo.io, Zapier and Google Drive connectors attached. Cloud runs need the plugin and the `pipeline/` data in a private GitHub repo so each run can load the plugin and commit its results.

### Upgrading to Smartlead Pro

Pro adds the API and webhooks. Then: a GHL workflow (Tag added `send-approved` → Custom Webhook to Smartlead's add-leads endpoint, with the API key kept in GHL) replaces the CSV upload, and a Smartlead reply webhook → GHL Inbound Webhook workflow replaces Zapier reply detection. Set `smartlead_plan: pro` and the approval becomes a single "approve" message.

## Usage

```
/cleaning-pipeline setup
/cleaning-pipeline daily
/cleaning-pipeline uploaded
/cleaning-pipeline sync
/cleaning-pipeline contract-map segur-cleaning
/cleaning-pipeline verify 2026-12-08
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
├── batches/<date>.json
├── outbox/smartlead-<date>.csv
├── reports/<date>.md
├── suppression.txt
├── enrich-log.csv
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

- **CASL by default:** with `compliance: casl` (required for Canadian senders), a lead is emailed only if its address is shown publicly published, with the source page recorded; others go to the call list. Every email carries company, mailing address, a second contact method and an unsubscribe line. See `skills/commercial-cleaning-ops/references/compliance.md`. Not legal advice.
- Nothing is sent by the plugin: cold email goes out only when you upload an approved, verified batch to Smartlead. Proposals and client messages are drafts.
- Apollo email reveals run without asking only when `auto_enrich` is on, and only up to `daily_lead_cap` a day; the hook counts them.
- Contract drafts are not legal advice; have an attorney review them.
- Production rates and price ranges are industry starting points; replace them with your own measured rates in settings.
- No alarm codes or passwords are stored anywhere.

## Privacy

The plugin itself collects nothing. Lead and client data goes only to services you connect: Apollo.io ([privacy policy](https://www.apollo.io/privacy-policy)) and HighLevel ([privacy policy](https://www.gohighlevel.com/privacy-policy)). Local working files stay in your project's `pipeline/` folder.
