# QA and Operations

## Inspection scoring

Inspect each area on the site checklist. Score each item:

| Score | Meaning |
|---|---|
| 3 | Meets spec |
| 2 | Minor miss (spot, one item missed) |
| 1 | Clear miss, visible to the client |
| 0 | Not done |
| N/A | Not applicable this visit |

**Area score** = points earned ÷ points possible × 100. **Site score** = average of area scores, with restrooms and clinical areas weighted ×2.

| Site score | Rating | Action |
|---|---|---|
| 95–100 | Excellent | Share with client |
| 85–94 | Acceptable | Fix misses next visit |
| 75–84 | Needs improvement | Retrain crew within 48 h, re-inspect within 1 week |
| < 75 | Failing | Supervisor on site next visit, corrective action plan to client |

Inspect weekly for the first 60 days of a new account, then every 2 weeks. Offer the client a joint inspection monthly.

## Inspection report format

```
# Inspection: <site> — <date>
Inspector: <name> | Crew: <names> | Site score: <n> (<rating>)
| Area | Score | Misses |
...
## Corrective actions
- <miss> → <action> — owner — due date
## Photos / notes
```

## Complaint handling

1. **Acknowledge within 2 business hours** with the specific issue restated.
2. **Fix within 24 hours** (or next scheduled visit if sooner) and confirm with a photo when possible.
3. **Root cause:** missed task, untrained crew, short time, supplies, access. Record it.
4. **Prevent:** checklist change, retraining, or time/scope change. If it is a scope change, flag it for a pricing review.
5. **Log** in `pipeline/operations/<slug>/issues.md` and as a GHL note on the client contact; open a GHL task for the fix with a due date.

Three complaints in 30 days on one account is a retention risk: schedule a client meeting.

## Crew scheduling

- Hours per visit come from the estimate; split them across crew members so each shift fits labor-law limits and the site's access window.
- Assign a lead cleaner per site; record keys, alarm codes location (never the codes themselves), and access contacts.
- Build in 10% buffer per shift for travel between sites when routing multiple small accounts.
- Track budgeted vs. actual hours weekly; > 10% over budget for two weeks means re-estimate or retrain.

## Schedule format

```
# Schedule: <site>
| Day | Start–End | Crew | Areas | Budget h |
```
