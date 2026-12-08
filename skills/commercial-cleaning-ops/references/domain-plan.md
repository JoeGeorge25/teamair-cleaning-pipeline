# Sending Domain Plan (TeamAir client onboarding)

Every client uses two kinds of email:

| Purpose | Domain | Examples |
|---|---|---|
| **Cold outreach** (first-touch prospect emails, Smartlead) | Separate lookalike domains bought for the client | getsparkleclean.com, sparklecleanteam.com |
| **Warm conversations, proposals, contracts** | The client's **main** business domain, through GoHighLevel | maria@sparkleclean.com, sent from `mail.sparkleclean.com` |

Cold domains protect the client's real email: if one collects complaints or lands on a blocklist, their company email is untouched. As soon as a prospect replies with interest, the conversation moves to the main domain.

TeamAir AI follows the same rule: cold outreach from **getteamairai.com**; proposals, contracts and client email from **teamairaileadengine.com** (settings `proposal_email`).

## 1. How many cold domains and inboxes

| Tier | Cold domains | Inboxes | Max cold sends per inbox per day (incl. follow-ups) |
|---|---|---|---|
| Starter | 1 | 1 | 30 |
| Contract Engine | 2 | 2 (one per domain) | 30 |
| Full Lifecycle | 2–4 | 4 | 30 |

Never more than 2 inboxes per cold domain. Never send cold email from the client's main domain.

## 2. Naming rules

- Brand name plus a prefix or suffix: `get`, `try`, `hello`, `team`, `hq`, `dfw`, `services`, `pro`. Examples for "Sparkle Clean": getsparkleclean.com, sparklecleanteam.com, trysparkleclean.com, sparklecleandfw.com.
- **.com only.** No hyphens, no numbers, no misspellings or swapped letters (they look like phishing).
- Check that the name isn't another company's brand or trademark, and isn't on a blocklist (search the name; check it on a blocklist lookup such as MXToolbox).
- Inbox names use the owner's or a salesperson's **real** first name (maria@…); never role addresses such as info@ or sales@ for cold email.

## 3. Ownership and cost

- Register domains in the **client's own registrar account** (Cloudflare or Porkbun), with TeamAir added as a user. The client keeps them if they leave (proposal terms).
- Domains about $10–12 a year each; Zoho Mail Lite about $1–1.25 per inbox a month. Covered by the setup fee and the monthly unit costs in `teamair-offer.md`.
- Turn on auto-renew and domain privacy.

## 4. DNS setup for each cold domain (day 1)

| Record | Value |
|---|---|
| MX | The three MX records Zoho Mail admin shows for the account's data centre (US accounts: mx.zoho.com, mx2.zoho.com, mx3.zoho.com) |
| SPF (TXT on `@`) | The SPF value Zoho shows for the data centre (US accounts: `v=spf1 include:zoho.com ~all`). One SPF record only; Smartlead sends through Zoho's servers, so no other include is needed |
| DKIM (TXT) | The selector and key generated in Zoho Mail admin → Domains → Email configuration |
| DMARC (TXT on `_dmarc`) | Start with `v=DMARC1; p=none; rua=mailto:<reports inbox>`; move to `p=quarantine` after 30 days of clean reports |
| Website forward | 301 redirect of the domain (and `www`) to the client's main website |
| Custom tracking domain | Not needed: open and click tracking stay off |

Verify with Zoho's domain checker and an SPF/DKIM/DMARC lookup before warm-up starts.

## 5. Warm-up (days 1–21)

- Connect each inbox to Smartlead and turn on warm-up the day DNS checks pass.
- No prospect emails for **at least 14 days, ideally 21**. First prospects go out in week 3–4, as the proposal timeline says.
- Ramp after launch: 10 new prospects per inbox per day for week 1, then up to the tier's monthly cap. Keep warm-up running permanently.
- Watch the DMARC reports and Smartlead's warm-up health: pause an inbox if its reputation drops or bounces pass 3%.

## 6. Main domain in GoHighLevel (for proposals and replies)

- In the client's GHL sub-account: Settings → Email Services → add a **dedicated sending domain** on a subdomain of their main domain, e.g. `mail.sparkleclean.com`. Add the DNS records GHL shows (SPF, DKIM, return path). Their website and existing company email are unaffected.
- Set the GHL "from" address to the owner's real address on the main domain (maria@sparkleclean.com).
- Proposals, walkthrough confirmations, contracts (GHL Documents & Contracts for e-signature) and follow-ups after a positive reply all send from here.
- If the client's main domain has no DMARC record, add `v=DMARC1; p=none; rua=…` so their proposals authenticate.

## 7. Signature (all cold domains)

Owner's name and title, company legal name, the client's **physical mailing address** (CAN-SPAM), phone, main website, and the unsubscribe line. The signature links only to the main website, never to a cold domain.

## 8. Checklist (copy into `pipeline/clients/<slug>/setup-checklist.md`)

- [ ] Tier confirmed: <Starter | Contract Engine | Full Lifecycle> → <n> cold domains, <n> inboxes
- [ ] Cold domain names chosen and checked (rules in section 2)
- [ ] Domains registered in the client's registrar account; TeamAir added; auto-renew and privacy on
- [ ] Zoho Mail inboxes created with real first names
- [ ] MX, SPF, DKIM, DMARC added and verified; website forward working
- [ ] Inboxes connected to Smartlead; warm-up started on <date>; first prospects no earlier than <date + 14–21 days>
- [ ] GHL dedicated sending domain on `mail.<main domain>` verified; from address set
- [ ] Main domain DMARC record present
- [ ] Signature with physical address and unsubscribe line added to the campaign template
- [ ] Client's settings file: `sending_email`, `compliance: can-spam`, `mailing_address`, tier volume as `daily_lead_cap`
