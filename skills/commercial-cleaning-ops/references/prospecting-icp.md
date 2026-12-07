# Prospecting: Ideal Client Profile and Apollo.io

## Ideal client profile (defaults; the settings file overrides)

| Segment | Size signal | Typical buyer titles |
|---|---|---|
| Office / corporate | 20–500 employees, single site ≥ 5,000 sq ft | Office Manager, Facilities Manager, Operations Manager, COO, Executive Assistant |
| Medical / dental | Practices with 2+ providers, clinics, surgery centers | Practice Manager, Office Manager, Administrator |
| Schools / daycare / private schools | Private K-12, charter, daycare chains | Business Manager, Director of Operations, Head of School |
| Warehouse / logistics / light industrial | 25–1,000 employees | Plant Manager, Facilities Manager, Operations Manager, HR Manager |
| Property management | Firms managing commercial or multi-family portfolios | Property Manager, Regional Property Manager, Facilities Director |
| Retail / showroom / auto dealership | Multi-location or large single site | Store Manager, General Manager, Operations Director |
| Gyms, churches | Single site with frequent use | General Manager, Church Administrator |

## Apollo.io search approach

1. **Companies:** use `apollo_mixed_companies_search` with the service-area location (city or state from settings, plus radius cities), industry keywords for the target segment, and employee range.
2. **People:** use `apollo_mixed_people_api_search` filtered to the companies found and the buyer titles above. Searching does not spend credits.
3. **Enrichment** (`apollo_people_match`, `apollo_people_bulk_match`, `apollo_organizations_enrich`, `apollo_agent_bulk_enrich`) **spends credits**: state the estimated cost and get the user's go-ahead first; the plugin's hook will also ask.
4. Never create Apollo contacts, sequences or emails: GoHighLevel is the CRM and outreach is draft-only.

## Lead score (0–100)

| Factor | Points |
|---|---|
| Segment matches ICP | 0–20 |
| Inside service area (≤ settings radius) | 0–15 |
| Size fits target sq ft / headcount | 0–15 |
| Decision-maker with verified email or direct phone | 0–15 |
| Trigger: new location, move, expansion, hiring facilities staff, poor cleaning reviews, contract renewal season | 0–20 |
| Multi-site potential | 0–10 |
| Compliance-heavy segment the contractor is qualified for (medical, schools) | 0–5 |

**A** ≥ 75: walkthrough-ready, prioritize. **B** 55–74: nurture sequence. **C** < 55: hold, do not push to GHL unless asked.

## Lead file format (`pipeline/leads/<slug>.md`)

```
# <Company>
Segment: <segment> | Score: <n> (<A/B/C>) | Location: <city, state> | Est. size: <sq ft / employees>
Website: <url> | Apollo org id: <id> | GHL contact id: <id> | GHL opportunity id: <id>
## Why this lead
- <trigger and evidence, with source>
## Contacts
| Name | Title | Email | Phone | LinkedIn |
## Notes
```
