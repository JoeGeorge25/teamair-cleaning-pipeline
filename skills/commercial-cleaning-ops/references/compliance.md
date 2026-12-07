# Email Compliance: CASL and CAN-SPAM

Settings field `compliance` picks the rules. Use `casl` whenever the sender is in Canada (CASL covers messages sent from a computer in Canada, whatever the recipient's country) or any recipient is in Canada. `can-spam` is only for a US sender emailing US recipients. When unsure, use `casl`: it is the stricter rule and satisfies CAN-SPAM too. This is operational guidance, not legal advice.

## CASL (Canada's Anti-Spam Legislation)

A commercial email needs **consent** plus **identification** plus an **unsubscribe mechanism**.

### Consent basis for cold B2B email: implied consent by conspicuous publication
All three must hold, and the evidence must be recorded per lead:
1. The recipient's **exact email address is conspicuously published**: visible on their organization's website (team, contact, staff directory page), an industry or business directory, or their public professional profile, by them or their organization.
2. The publication is **not accompanied by a statement** that they do not want unsolicited commercial messages (e.g. "no solicitations", "vendors do not email").
3. The message is **relevant to their business role** (cleaning services to a facility manager, office manager, practice manager, property manager, operations lead: yes; to a dentist's hygienist or a teacher: no).

Not sufficient on its own: an address revealed or guessed by a data provider (Apollo), an address inferred from a pattern (first.last@), a personal address, a generic role inbox found only in a data provider. Leads without published-source evidence are **held from email** and routed to the call/LinkedIn list.

Evidence to record in the lead file and batch (`consent`):
```json
"consent": {
  "basis": "conspicuous-publication",
  "source_url": "https://example.com/our-team",
  "found_text": "Pat Lee, Practice Manager — pat.lee@example.com",
  "no_solicitation_notice": false,
  "role_relevant": true,
  "checked_at": "2026-12-08T09:30:00Z"
}
```

### Identification (in every email)
- Sender's name and the business the message is sent on behalf of (`company_name`).
- Mailing address (`mailing_address`; a PO box is acceptable).
- At least one more contact method: phone, email or website (`phone` or `website` from settings).

### Unsubscribe
- Every email includes a clear unsubscribe option at no cost (replying "unsubscribe" counts when replies are monitored; a link is better).
- Honour it within **10 business days** (the pipeline's `sync` stage does it within 1 day) and keep the mechanism working for 60 days after sending.
- Unsubscribed addresses go to `pipeline/suppression.txt` and GHL DND, permanently.

### Records
Keep consent evidence for as long as you email the person plus three years. The lead files and `pipeline/batches/` are that record; do not delete them.

## CAN-SPAM (US sender to US recipients only)
No consent needed for B2B cold email, but: accurate From and subject lines, identify the message as an ad where applicable, a valid physical postal address, a clear opt-out honoured within 10 business days.

## Practical effect on the pipeline
- `lead-prospector` searches the company website and public pages for each buyer's published address and records `consent`.
- `send-verifier` fails any lead whose `consent` is missing or incomplete when `compliance: casl`.
- `build_smartlead_csv.py --compliance casl` refuses to export a lead without `consent.source_url`.
- The campaign template signature carries company, mailing address, phone or website, and the unsubscribe line.
