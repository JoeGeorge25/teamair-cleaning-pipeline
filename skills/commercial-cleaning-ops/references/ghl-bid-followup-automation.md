# GHL automation: follow-ups and AI replies after a bid or proposal

Two flows, built the same way in GHL. **A** runs in TeamAir AI's own account after we send a contractor our service proposal. **B** runs in each client contractor's account after they send a cleaning bid to a facility. Build B once in TeamAir's account as the template, then copy it into each client's account (or snapshot it).

The GHL API cannot create or read workflow steps, so a person builds them in **Automation > Workflows** from this spec. The pipeline's part is to set the tag and fields that start them (see the end).

Fields and tags already created in TeamAir's account (2026-12-16):

| Item | Merge key / name |
|---|---|
| AI Reply Intent (text) | `{{contact.ai_reply_intent}}` |
| AI Reply Draft (large text) | `{{contact.ai_reply_draft}}` |
| Proposal Sent Date (date) | `{{contact.proposal_sent_date}}` |
| Bid fields (existing) | `{{contact.bid_client_name}}`, `{{contact.bid_building_type}}`, `{{contact.bid_monthly_total}}`, `{{contact.bid_visits_per_week}}`, `{{contact.bid_job_summary}}` |
| Tags | `stage-proposal-sent` (A), `bid-sent` (B), `proposal-no-reply`, `bid-no-reply` |

Existing tags reused: `replied`, `ai-handled`, `human-takeover`, `do-not-contact`. The existing **Opt-Out** workflow handles opt-outs.

## Ground rules for both flows

- **AI drafts, a person sends.** The AI never sends a reply about price, scope, start dates or contract terms by itself; a wrong number in a bid reply costs the account. Turn on auto-send later only for scheduling replies, once drafts have proven accurate for a few weeks.
- **Stop on reply.** In each follow-up workflow, open **Settings** and turn on **Stop on response**, and the reply workflow also removes the contact from the follow-up workflow.
- **Send from the right address.** Flow A sends from `joe@teamairaileadengine.com` (main domain), never the cold domain. Flow B sends from the contractor's own business email.
- **Business hours.** Each Send Email step: send window Mon–Fri 8:00 am–5:00 pm in the contact's time zone.
- **Email only** until the account has A2P 10DLC registration for US texting. Add SMS steps after that.
- Every email keeps the signature with the physical address and a one-line opt-out ("Reply 'stop' and I won't follow up again.").

## Flow A: TeamAir proposal follow-up (our sales)

**Workflow 1: "Proposal Follow-Up (TeamAir)"**
- Trigger: **Contact Tag** added = `stage-proposal-sent`.
- Settings: Stop on response ON; Allow re-entry OFF.
- Steps:
  1. Update contact field: Proposal Sent Date = current date.
  2. Wait 1 day → Send Email A1.
  3. Wait 2 days → Send Email A2.
  4. Wait 4 days → Send Email A3.
  5. Wait 7 days → Send Email A4.
  6. Wait 3 days → Add tag `proposal-no-reply` → Internal notification to Joe: "No reply to proposal: {{contact.name}}. Call or close." → Create task "Call {{contact.name}} about the proposal", due in 1 day.

**A1 (day 1).** Subject: `Your TeamAir AI proposal`
> Hi {{contact.first_name}},
>
> Checking the proposal reached you and opens fine. If anything in it doesn't match what we discussed, tell me and I'll correct it today.
>
> Joe

**A2 (day 3).** Subject: `Questions on the proposal?`
> Hi {{contact.first_name}},
>
> Any questions on the proposal? Reply here, or pick a 10-minute slot and I'll go through it with you: https://api.leadconnectorhq.com/widget/booking/Ny24myQtqglIW2NuPlrn
>
> Joe

**A3 (day 7).** Subject: `Next step for {{contact.company_name}}`
> Hi {{contact.first_name}},
>
> If you'd like to go ahead, reply "go" and I'll send the agreement and payment link. If the timing isn't right, tell me when to check back and I will.
>
> Joe

**A4 (day 14).** Subject: `Close the file?`
> Hi {{contact.first_name}},
>
> Should I close the file on the proposal for now? A one-word reply is fine: "go", "later" or "no".
>
> Joe

## Flow B: contractor bid follow-up (the client's customers)

**Workflow 2: "Bid Follow-Up"**
- Trigger: **Contact Tag** added = `bid-sent`.
- Settings: Stop on response ON; Allow re-entry OFF.
- Steps:
  1. Update contact field: Proposal Sent Date = current date.
  2. Wait 2 days → Send Email B1.
  3. Wait 3 days → Send Email B2.
  4. Wait 5 days → Send Email B3.
  5. Wait 11 days → Send Email B4.
  6. Wait 4 days → Add tag `bid-no-reply` → Internal notification to the owner → Create task "Call {{contact.name}} about the {{contact.bid_client_name}} bid".

**B1 (day 2).** Subject: `Cleaning proposal for {{contact.bid_client_name}}`
> Hi {{contact.first_name}},
>
> Following up on our cleaning proposal for {{contact.bid_client_name}}. Did it reach everyone who needs to see it? I'm happy to walk anyone through the options or adjust the scope.
>
> {{user.name}}, {{location.name}}

**B2 (day 5).** Subject: `Schedule for {{contact.bid_client_name}}`
> Hi {{contact.first_name}},
>
> Quick question on the proposal: does a schedule of {{contact.bid_visits_per_week}} visits a week fit, or would another frequency work better? We can re-price it the same day.
>
> {{user.name}}, {{location.name}}

**B3 (day 10).** Subject: `Comparing bids?`
> Hi {{contact.first_name}},
>
> If you're comparing bids, I'm happy to go through ours line by line so it's a fair comparison. Would a 10-minute call this week help?
>
> {{user.name}}, {{location.name}}

**B4 (day 21).** Subject: `Close out our proposal?`
> Hi {{contact.first_name}},
>
> Should I close out our proposal for {{contact.bid_client_name}} for now? If the timing changes, reply any time and we'll refresh the numbers.
>
> {{user.name}}, {{location.name}}

## Reply handling with AI (one workflow per account)

**Workflow 3: "Bid & Proposal Reply - AI Draft"**
- Trigger: **Customer Replied**, filters: reply channel = Email; contact tag includes `stage-proposal-sent` **or** `bid-sent`.
- Steps:
  1. Remove from workflow: "Proposal Follow-Up (TeamAir)" and "Bid Follow-Up".
  2. Add tags `replied`, `ai-handled`.
  3. **GPT action (Workflow AI, "GPT powered by OpenAI")**, prompt *Classify*, output to field **AI Reply Intent**:
     > Classify this reply to a cleaning proposal into exactly one word: accept, question, price, schedule, not-now, lost, opt-out, other. Reply: {{message.body}}
  4. GPT action, prompt *Draft*, output to field **AI Reply Draft**:
     > You draft a reply for {{location.name}} to a prospect who received a proposal. Their message: {{message.body}}. Known facts, the only ones you may use: client {{contact.bid_client_name}}, building {{contact.bid_building_type}}, {{contact.bid_visits_per_week}} visits a week, {{contact.bid_monthly_total}} per month, scope: {{contact.bid_job_summary}}. Rules: under 90 words; plain text; never change, discount or invent a price, date, term, certification or guarantee; if they ask for something not in the facts, say you'll confirm and get back to them today; if they accept, thank them and say the agreement follows; end with one clear next step. Sign as {{user.name}}.
     (For Flow A, the bid fields are blank; the facts are the proposal's tier and price, so add "TeamAir AI service proposal; prices as in the proposal sent" to the prompt in TeamAir's account.)
  5. If/Else on **AI Reply Intent**:
     - `opt-out` → add tag `do-not-contact` (the existing Opt-Out workflow takes over); stop.
     - `accept` → add tag `human-takeover`; internal notification "ACCEPTED: send agreement to {{contact.name}}"; create task due today.
     - `lost` → internal notification; the user moves the opportunity to Lost with the reason.
     - `not-now` → wait 60 days → add to "5. Long-Term Nurture".
     - all others → add tag `human-takeover`.
  6. Internal notification (email and app) to the owner: subject "Reply from {{contact.name}}: {{contact.ai_reply_intent}}", body = their message plus **AI Reply Draft**, with "Review, edit and send from Conversations."

If the account has **Conversation AI** (AI Agents) with the email channel, it can replace steps 3–4: set it to **Suggestive** mode (drafts appear in Conversations for a person to send), never Auto-Pilot, with the same rules as the draft prompt as its instructions.

**Check before publishing:** send a test proposal to yourself with the tag, reply "Can you do 3 nights instead of 5?", and confirm: the follow-up stopped, the intent is `schedule`, the draft keeps the price unchanged, and the notification arrived.

## Pipeline side

- **Flow A:** when the user confirms a TeamAir proposal was sent, the proposal stage moves the opportunity to **Proposal Sent** and adds the tag `stage-proposal-sent`, which starts Workflow 1. Do not draft separate follow-up emails in `pipeline/next-actions.md`; add only the day-17 call reminder.
- **Flow B:** when a client contractor confirms a facility bid was sent, the proposal stage sets the bid fields on the facility contact from the estimate (`bid_client_name`, `bid_building_type`, `bid_visits_per_week`, `bid_monthly_total` for the recommended option, `bid_annual_total`, `bid_job_summary` in one sentence) and then adds the tag `bid-sent`. Fields first, tag second, so the emails never go out with blanks.
- Reply drafts for proposals come from GHL, not `sync`; `sync` keeps handling replies to cold outreach (Zoho).
