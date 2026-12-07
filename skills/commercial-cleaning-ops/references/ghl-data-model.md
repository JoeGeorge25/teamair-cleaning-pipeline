# GoHighLevel Data Model

The plugin's `ghl` MCP server connects to HighLevel's official MCP endpoint with a location-scoped Private Integration Token; tools appear as `mcp__plugin_cleaning-pipeline_ghl__<tool>`. **Always pass `locationId` = settings `ghl_location_id`** on every call that accepts it: contact tools fail with 422 without it (pipeline reads happen to work without it).

## Tools the pipeline uses (verified against the live server)

| Need | Tool |
|---|---|
| Find a contact (dedupe) | `contacts_get-contacts` (search by company, email or name) |
| Create or update a contact | `contacts_upsert-contact` (preferred) or `contacts_create-contact` / `contacts_update-contact` |
| Tag a contact | `contacts_add-tags` |
| Read pipelines and stage ids | `opportunities_get-pipelines` |
| Find a contact's opportunity | `opportunities_search-opportunity` |
| Move stage, set value, mark won/lost | `opportunities_update-opportunity` (`body_pipelineStageId`, `body_monetaryValue`, `body_status`) |
| Read open tasks | `contacts_get-all-tasks` |

HighLevel's MCP server has **no tools to create opportunities, add notes or create tasks**. The pipeline works around this:

- **Opportunities are created by a GHL workflow**, not by the agents. The user sets one up once in GHL: *Trigger: Contact Tag added = `cleaning-lead` → Action: Create/Update Opportunity in pipeline "Commercial Cleaning", stage "New Lead", name "{{contact.company_name}} — Commercial Cleaning"*. After tagging a contact, find its opportunity with `opportunities_search-opportunity`; if it is not there yet, say the workflow may be missing or still running and continue with local files.
- **Stage history goes in tags**: add a `stage-<stage>` tag at each stage (e.g. `stage-estimating`) so it is visible on the contact.
- **Notes and next actions live in local files**: each stage appends a dated entry to `pipeline/activity.md` (`YYYY-MM-DD | <company> | <stage> | <summary> | <file path>`), and every next human action is appended to `pipeline/next-actions.md` as a checkbox with a due date. `/cleaning-pipeline status` reads both.

## Pipeline

Pipeline named in settings (default **Commercial Cleaning**), created by the user in the GHL UI with these stages. Map names to stage ids with `opportunities_get-pipelines`; if the pipeline or a stage is missing, report it and continue with local files.

| Stage | Entered when | Agent |
|---|---|---|
| New Lead | Lead scored A or B, tagged `cleaning-lead` (workflow creates the opportunity) | lead-prospector |
| Outreach Drafted | Copy verified and exported to the day's Smartlead CSV | daily run |
| Contacted | User uploads the batch to Smartlead (`/cleaning-pipeline uploaded`) | uploaded stage |
| Walkthrough Scheduled | Site visit booked | (user) |
| Estimating | Walkthrough data received | cleaning-estimator |
| Proposal Sent | Human confirms proposal sent | proposal-writer |
| Won | Signed | (user) |
| Onboarding | Scope, contract draft, checklists, kickoff prepared | onboarding-coordinator |
| Active Account | First service done | operations-manager |
| Lost | Any time; record reason | (user) |

With `market: cleaning-contractors` (TeamAir AI's own sales), use pipeline **TeamAir AI - Cleaning Contractors** with stages: New Lead, Outreach Drafted, Contacted, Interested, Contract Map Sent, Demo Booked, Proposal Sent, Won, Onboarding, Active Client, Lost. `sync` moves interested replies to **Interested**; the `contract-map` stage moves to **Contract Map Sent** once the user confirms the reply went out; the user moves Demo Booked, Won and Lost.

Agents move an opportunity only into the stage they own. Stages marked (user) move only when the user says so.

## Contacts

- **Fields:** first/last name, email, phone, company name, address, city, state, website, source = "Apollo.io".
- **Tags:** `cleaning-lead`, segment tag (`seg-office`, `seg-medical`, `seg-school`, `seg-warehouse`, `seg-property-mgmt`, `seg-retail`, `seg-gym`, `seg-church`), grade tag (`grade-a`, `grade-b`), stage tags, reply tags (`replied`, `hot`, `nurture`), `do-not-contact` (with DND on) for opt-outs and bounces, `client` once won.

## Opportunities

- **Monetary value:** annual contract value from the estimate (0 until estimated).
- **Status:** open / won / lost.

## Never

- Use `conversations_send-a-new-message`, email templates, social posting or blog tools.
- Trigger workflows other than by the `cleaning-lead` tag described above.
- Remove tags or delete anything.
