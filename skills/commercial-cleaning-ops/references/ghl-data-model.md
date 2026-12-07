# GoHighLevel Data Model

The plugin's `ghl` MCP server connects to HighLevel's official MCP endpoint. Its tools appear as `mcp__plugin_cleaning-pipeline_ghl__<tool>`. Tool names come from HighLevel and can change: list the available `ghl` tools before the first call in a session and use the closest match (contacts: search/get/create/update/upsert, add tags, notes, tasks; opportunities: search/get/create/update; pipelines: get). Search for an existing contact before creating one, to avoid duplicates.

## Pipeline

One pipeline, named in settings (default **Commercial Cleaning**), with these stages in order. The GHL user creates the pipeline in the GHL UI; the plugin cannot create pipelines. Map stage names to stage ids with the get-pipelines tool.

| Stage | Entered when | Agent |
|---|---|---|
| New Lead | Lead scored A or B and pushed to GHL | lead-prospector |
| Outreach Drafted | Sequence written, waiting for human to send | outreach-writer |
| Contacted | Human confirms first touch sent | (user) |
| Walkthrough Scheduled | Site visit booked | (user) |
| Estimating | Walkthrough data received | cleaning-estimator |
| Proposal Sent | Proposal drafted and human confirms sent | proposal-writer |
| Won | Signed | (user) |
| Onboarding | Scope, contract draft, checklists, kickoff prepared | onboarding-coordinator |
| Active Account | First service done | operations-manager |
| Lost | Any time; record reason | (user) |

Agents may move an opportunity only into the stage they own. Stages marked (user) move only when the user says so.

## Contacts

- **Fields:** first/last name, email, phone, company name, address, source = "Apollo.io", website.
- **Tags:** `cleaning-lead`, segment tag (`seg-office`, `seg-medical`, `seg-school`, `seg-warehouse`, `seg-property-mgmt`, `seg-retail`, `seg-gym`, `seg-church`), grade tag (`grade-a`, `grade-b`), `client` once won.

## Opportunities

- **Name:** `<Company> — Commercial Cleaning`
- **Monetary value:** annual contract value from the estimate (0 until estimated).
- **Status:** open / won / lost.

## Notes (one per stage event)

Prefix every note with the stage, e.g. `[Estimate] 8.6 h/visit, $5,993/mo, ACV $80,121 — file: pipeline/estimates/acme.json`. Keep notes under 1,000 characters; the local file holds the detail.

## Tasks

Create a task for every next human action, with a due date: "Send outreach email 1", "Book walkthrough", "Review and send proposal", "Review contract draft with attorney", "Kickoff meeting", "Fix inspection miss: <item>".

## Never

- Send SMS, email or messages through GHL conversations.
- Trigger workflows or campaigns.
- Delete contacts or opportunities.
