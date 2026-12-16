# Contract Map Autopilot (GHL)

The done-for-you system a client contractor runs on: their Contract Map facilities are contacted, interested managers book a walkthrough, the walkthrough notes become a priced three-option bid, the bid is sent, followed up and every reply is read and answered by AI. The owner does two things: the walkthrough, and one tap to approve each bid (or none, in auto mode).

Part 1 is the client system. Part 2 is the same follow-up and reply pattern for TeamAir's own proposals.

## How the pieces connect

| Step | Where it runs | Starts when |
|---|---|---|
| 1. Contact the 25 map facilities | snov.io, from the client's warmed outreach domains | Map approved by the client; contacts imported with tag `map-facility` |
| 2. Read replies, offer a walkthrough | GHL workflow W1 (AI) | A facility replies |
| 3. Walkthrough booked, reminders, notes form | GHL workflow W2 | Appointment booked on the client's "Walkthrough" calendar |
| 4. Price the bid | `scripts/bid_engine.py`, scheduled hourly | Tag `walkthrough-submitted` |
| 5. Owner approves | GHL workflow W3 | Tag `bid-ready` or `bid-needs-review` |
| 6. Send the bid | GHL workflow W4 | Stage **Bid Approved** |
| 7. Follow up | GHL workflow W5 | Tag `bid-sent` |
| 8. Read replies to the bid, answer or hand over | GHL workflow W6 (AI) | A bid contact replies |

The GHL API cannot create or read workflow steps, so a person builds W1–W6 in **Automation > Workflows** from this spec, once, in TeamAir's account; then it is copied into each client account with a snapshot. Fields, tags and the bid engine are already done.

## Setup per client account

- **Pipeline "Contract Map Autopilot"**, stages: Map Facility, Contacted, Replied, Walkthrough Booked, Walkthrough Done, Bid Review, Bid Approved, Bid Sent, Won, Lost, Nurture.
- **Calendar "Walkthrough"**: 45 minutes, owner's availability, location = the facility address (ask in the booking form).
- **Custom values**: `{{custom_values.owner_name}}`, `{{custom_values.company_name}}`, `{{custom_values.company_phone}}`, `{{custom_values.company_address}}`, `{{custom_values.walkthrough_link}}`, `{{custom_values.bid_mode}}` (`review` or `auto`; start every client on `review`).
- **Replies must land in GHL.** Connect each client outreach mailbox to GHL Conversations (Settings > Integrations, Google or Outlook email sync), so replies to snov.io emails appear as GHL conversations and fire "Customer Replied". Use Google Workspace or Microsoft 365 for client outreach inboxes for this reason. Bid emails (W4 onward) go out from the client's own business address, never from the outreach domains.
- **Fields and tags** (created in TeamAir's account on 2026-12-16; the snapshot copies them):
  - Walkthrough form: `wt_building_type` (office, medical, dental, school, warehouse, retail, gym, church, common-area), `wt_total_sqft`, `wt_hard_floor_pct`, `wt_restroom_fixtures`, `wt_breakrooms`, `wt_visits_requested`, `wt_density` (easy, typical, dense), `wt_occupied` (no, yes), `wt_notes`.
  - Written by the bid engine: `bid_client_name`, `bid_building_type`, `bid_sqft`, `bid_visits_per_week`, `bid_monthly_total`, `bid_annual_total`, `bid_good_monthly`, `bid_good_schedule`, `bid_better_monthly`, `bid_better_schedule`, `bid_best_monthly`, `bid_best_extras`, `bid_job_summary`, `bid_ready_date`, and for the owner only `bid_owner_margin_note`, `bid_review_reason`.
  - AI: `ai_reply_intent`, `ai_reply_draft`. Dates: `proposal_sent_date`.
  - Tags: `map-facility`, `walkthrough-submitted`, `bid-ready`, `bid-needs-review`, `bid-approved`, `bid-sent`, `bid-no-reply`, `bid-won`, plus existing `replied`, `ai-handled`, `human-takeover`, `do-not-contact`.

## Rules the AI works under (W1 and W6)

- It may **send on its own** only: a walkthrough booking link, an answer that uses only the facts in the contact's fields, a polite close for "not now", and a thank-you that says the agreement follows.
- It **never** sends a changed, discounted or new price, a start date, a contract term, an insurance or certification claim, or anything it is unsure of. Those go to the owner as a draft with the tag `human-takeover`.
- Opt-outs get no reply: tag `do-not-contact` and mark DND (the existing Opt-Out workflow does this).
- Every AI email keeps the owner's signature, the company address and "Reply 'stop' and we won't follow up again."
- Email only until the client account has A2P 10DLC registration for US texting.

The GPT steps use GHL's **Workflow AI** action ("GPT powered by OpenAI"), which writes its answer into a contact field. If an account has Conversation AI with the email channel instead, run it in **Suggestive** mode for anything outside the auto-send list above.

**Classify prompt** (output to `ai_reply_intent`, used by W1 and W6):
> Classify this email reply into exactly one word from: interested, question, schedule, price, accept, not-now, lost, opt-out, wrong-person, other. Reply text: {{message.body}}

**Safety prompt** (output to a field `ai_reply_safe`; create it as a text field):
> Answer yes or no. Can this reply be answered fully using only these facts, without stating any new price, date, term, discount or credential? Facts: building {{contact.bid_building_type}}, {{contact.bid_job_summary}}; options Good {{contact.bid_good_monthly}}/month ({{contact.bid_good_schedule}}), Better {{contact.bid_better_monthly}}/month ({{contact.bid_better_schedule}}), Best {{contact.bid_best_monthly}}/month ({{contact.bid_best_extras}}); walkthrough booking link available. Reply: {{message.body}}

**Draft prompt** (output to `ai_reply_draft`):
> Write a reply email for {{custom_values.owner_name}} at {{custom_values.company_name}}, a commercial cleaning company, to {{contact.first_name}} at {{contact.company_name}}. Their message: {{message.body}}. Use only these facts: [same facts as the safety prompt]. Under 90 words, plain text, friendly and direct, no greeting line longer than "Hi {{contact.first_name}},". Never state a price, date, term, discount or credential that is not in the facts. If they want a walkthrough, give this link: {{custom_values.walkthrough_link}}. If something is not covered by the facts, say {{custom_values.owner_name}} will confirm today. End with one clear next step. Do not sign; the signature is added after.

## W1: Facility reply (outreach replies)

- Trigger: **Customer Replied**, channel Email, contact has tag `map-facility`, does not have `bid-sent`.
- Steps: add tag `replied`; move opportunity to **Replied**; GPT Classify; then branch on `ai_reply_intent`:
  - `interested`, `schedule`, `question` → GPT Draft → Send Email (subject `Re: {{contact.company_name}}`, body `{{contact.ai_reply_draft}}` + signature) → tag `ai-handled` → internal notification to owner "{{contact.company_name}} replied, walkthrough link sent".
  - `price` → GPT Draft → no send; tag `human-takeover`; notify owner with the draft: "They asked about price before a walkthrough. Suggest: price depends on the walkthrough; offer one."
  - `wrong-person` → GPT Draft (thank them, ask who handles cleaning contracts) → Send → notify owner.
  - `not-now` → send "Understood, thanks. I'll check back in a few months." → move to **Nurture** → wait 90 days → notify owner.
  - `opt-out` → tag `do-not-contact` (Opt-Out workflow) → move to **Lost**, reason "opted out".
  - `lost`, `other` → tag `human-takeover`; notify owner with their message.

## W2: Walkthrough booked

- Trigger: **Customer Booked Appointment**, calendar "Walkthrough".
- Steps: move to **Walkthrough Booked**; confirmation email to the contact now; reminder 24 h and 2 h before (reuse "2. Appointment Confirmation + Reminders" if it fits); internal notification to owner with the address.
- Wait until appointment end + 1 hour → internal notification and SMS to the owner: "Enter walkthrough notes for {{contact.company_name}}: open the contact, fill the Walkthrough fields, add tag walkthrough-submitted." (Or a GHL form "Walkthrough Notes" that maps to the `wt_*` fields and adds the tag; the form must carry the facility contact's email so it updates the right contact.)
- Wait 24 h → if no tag `walkthrough-submitted`, remind once more.
- Trigger on tag `walkthrough-submitted` (separate small workflow or a branch): move to **Walkthrough Done**.

## Bid engine (scheduled)

`python3 scripts/bid_engine.py --client pipeline/clients/<slug>.json`, run hourly by a scheduled Claude Code task per client. It reads contacts tagged `walkthrough-submitted`, prices Good, Better and Best with the client's own rates (onboarding collects them; never guessed), writes the `bid_*` fields, then tags `bid-ready`. It tags `bid-needs-review` with `bid_review_reason` when the billed rate is outside 1.6–2.6× wage, an office price is outside $0.08–0.40 per sq ft per month, the form is incomplete, or the notes field has text a person should check. Audit copies go to `pipeline/bids/<client>/`.

Options: **Good** = 2 fewer visits a week (minimum 1); **Better** = the visits the facility asked for (recommended); **Best** = Better plus a day porter, with hard-floor strip & wax quarterly and carpet extraction twice a year quoted per job.

## W3: Bid approval

- Trigger: tag `bid-ready` **or** `bid-needs-review` added.
- If `{{custom_values.bid_mode}}` = `auto` **and** tag is `bid-ready` → move to **Bid Approved** (W4 sends it).
- Otherwise → move to **Bid Review** → internal notification (email + app push) to the owner:
  > Bid ready for {{contact.bid_client_name}}: Good {{contact.bid_good_monthly}}, Better {{contact.bid_better_monthly}}, Best {{contact.bid_best_monthly}} per month. {{contact.bid_owner_margin_note}}. {{contact.bid_review_reason}}
  > To send it, move the opportunity to **Bid Approved** in the GHL app. To change it, edit the bid fields first.
- Wait 24 h → if still in **Bid Review**, remind the owner once.

## W4: Send the bid

- Trigger: **Pipeline Stage Changed** to **Bid Approved**.
- Steps: Send Email (from the client's business address), then add tag `bid-sent`, set `proposal_sent_date` to today, move to **Bid Sent**.

**Bid email.** Subject: `Cleaning proposal for {{contact.bid_client_name}}`
> Hi {{contact.first_name}},
>
> Thanks for walking me through {{contact.bid_client_name}}. Based on what we saw ({{contact.bid_job_summary}}), here are three options:
>
> Good: {{contact.bid_good_schedule}}, {{contact.bid_good_monthly}} per month
> Better (recommended): {{contact.bid_better_schedule}}, {{contact.bid_better_monthly}} per month
> Best: {{contact.bid_best_monthly}} per month. {{contact.bid_best_extras}}
>
> Prices are valid for 30 days. Reply with the option you'd like, or anything you'd change, and I'll send the service agreement.
>
> {{custom_values.owner_name}}
> {{custom_values.company_name}} · {{custom_values.company_phone}}
> {{custom_values.company_address}}

## W5: Bid follow-up

- Trigger: tag `bid-sent` added. Settings: **Stop on response** ON, re-entry OFF. Send window Mon–Fri 8 am–5 pm, contact's time zone.
- Wait 2 days → B1. Wait 3 days → B2. Wait 5 days → B3. Wait 11 days → B4. Wait 4 days → tag `bid-no-reply`, notify owner, task "Call {{contact.first_name}} about the bid".

**B1 (day 2).** Subject: `Cleaning proposal for {{contact.bid_client_name}}`
> Hi {{contact.first_name}}, following up on our cleaning proposal for {{contact.bid_client_name}}. Did it reach everyone who needs to see it? I'm happy to walk anyone through the options or adjust the scope.

**B2 (day 5).** Subject: `Schedule for {{contact.bid_client_name}}`
> Hi {{contact.first_name}}, quick question on the proposal: does {{contact.bid_better_schedule}} fit, or would another schedule work better? The Good option ({{contact.bid_good_schedule}}) is {{contact.bid_good_monthly}} per month.

**B3 (day 10).** Subject: `Comparing bids?`
> Hi {{contact.first_name}}, if you're comparing bids, I'm happy to go through ours line by line so it's a fair comparison. Would a 10-minute call this week help?

**B4 (day 21).** Subject: `Close out our proposal?`
> Hi {{contact.first_name}}, should I close out our proposal for {{contact.bid_client_name}} for now? If the timing changes, reply any time and we'll refresh the numbers.

Each with the W4 signature and "Reply 'stop' and we won't follow up again."

## W6: Bid reply (AI monitor)

- Trigger: **Customer Replied**, channel Email, contact has tag `bid-sent`.
- Steps: remove from W5; add tag `replied`; GPT Classify; GPT Safety; branch:
  - `accept` → send "Great, thank you. I'll send the service agreement today." → tag `bid-won`, `human-takeover` → notify owner "ACCEPTED: send the agreement to {{contact.name}}" + task due today. The owner moves the opportunity to **Won** when signed.
  - `question` or `schedule` **and** `ai_reply_safe` = yes → GPT Draft → Send Email `{{contact.ai_reply_draft}}` + signature → tag `ai-handled` → notify owner (FYI, with their message and the reply sent) → re-enter W5 from B2 after 3 days if no further reply.
  - `price` (negotiation), or `ai_reply_safe` = no, or `other` → GPT Draft → **no send**; tag `human-takeover`; notify owner with their message and the draft: "Review, edit and send from Conversations."
  - `not-now` → send "Understood. I'll check back in a couple of months; the numbers can be refreshed then." → move to **Nurture** → wait 60 days → notify owner.
  - `lost` → move to **Lost**; notify owner (ask why, if they're open to saying).
  - `opt-out` → tag `do-not-contact`; move to **Lost**.

**Test before publishing:** make a test contact with your own email, fill the walkthrough fields, add `walkthrough-submitted`, run the bid engine, approve, then reply three times: "Can you do 3 nights instead?" (should auto-answer with the Good option), "Can you do $1,500?" (must hold for the owner), "stop" (DND, no reply).

## Part 2: TeamAir's own proposals (our sales)

Same pattern, in TeamAir's account, pipeline **TeamAir AI - Cleaning Contractors**.

- **Follow-up workflow:** trigger tag `stage-proposal-sent` (added by the pipeline when Joe confirms a proposal was sent). Stop on response ON. Send from `joe@teamairaileadengine.com`, never the cold domain. Wait 1 day → A1; 2 days → A2; 4 days → A3; 7 days → A4; 3 days → tag `proposal-no-reply`, task "Call {{contact.name}}".
  - **A1** `Your TeamAir AI proposal`: "Checking the proposal reached you and opens fine. If anything in it doesn't match what we discussed, tell me and I'll correct it today."
  - **A2** `Questions on the proposal?`: "Any questions on the proposal? Reply here, or pick a 10-minute slot and I'll go through it with you: https://api.leadconnectorhq.com/widget/booking/Ny24myQtqglIW2NuPlrn"
  - **A3** `Next step for {{contact.company_name}}`: "If you'd like to go ahead, reply "go" and I'll send the agreement and payment link. If the timing isn't right, tell me when to check back and I will."
  - **A4** `Close the file?`: "Should I close the file on the proposal for now? A one-word reply is fine: "go", "later" or "no"."
- **Reply workflow:** as W6, with facts = the tier and price in the proposal. Auto-send only scheduling (booking link) and "not now"; `accept` sends "Great, I'll send the agreement and payment link today" and notifies Joe; everything about price or terms is a draft for Joe.

## Pipeline side

- Proposal stage (TeamAir): on the user's confirmation, move to **Proposal Sent** and add `stage-proposal-sent`. No hand-written follow-ups.
- Facility bids: the bid engine sets fields before the tag, so no email can go out with blanks.
- Cold-outreach replies for TeamAir itself are still handled by `/cleaning-pipeline sync` (Zoho).
- **Before the first client goes live:** a GHL token that can act in the client's sub-account (an agency-level integration), the client file `pipeline/clients/<slug>.json` with their own rates and location id, and the hourly scheduled task for the bid engine.
