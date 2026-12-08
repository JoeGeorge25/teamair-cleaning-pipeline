# Prospecting: Ideal Client Profile and Apollo.io

Settings `market` chooses the target: `facilities` (a cleaning contractor finding buildings to clean: the profile below) or `cleaning-contractors` (TeamAir AI selling this pipeline to cleaning companies: see the last section).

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

1. **Companies:** use `apollo_organizations_lookup` (free) with the location, NAICS or keyword tags and employee range. `apollo_mixed_companies_search` returns fuller data but costs **1 credit per request**; use it only when lookup data is not enough, and count it against the budget.
2. **People:** use `apollo_mixed_people_api_search` (free; returns no emails) filtered to the companies found and the buyer titles.
3. **Enrichment** (`apollo_people_match`, `apollo_people_bulk_match`, `apollo_organizations_enrich`, `apollo_agent_bulk_enrich`) **spends credits**: in the daily run with `auto_enrich: true`, reveal only A/B leads within `daily_lead_cap` and the monthly budget (the hook enforces the daily cap); otherwise state the estimated cost and get the user's go-ahead first.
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

## Market: cleaning contractors (TeamAir AI)

**Who:** independent commercial cleaning / janitorial companies, 5–100 employees, headquartered in the target metro (start: Dallas–Fort Worth: Dallas, Fort Worth, Plano, Irving, Arlington, Garland, Frisco, Richardson, Carrollton, Grand Prairie, McKinney, Denton).

**Apollo filters:** `organization_naics_codes: ["56172"]` (janitorial services), `organization_locations` = the metro cities, `organization_num_employees_ranges: ["5,10","11,50","51,100"]`. Also try keyword tags `commercial cleaning`, `janitorial services`, `office cleaning`, `facility services` to catch mis-coded firms.

**Exclude** (check name and website):
- Franchise brands and their franchisees: Jan-Pro, Coverall, Anago, Vanguard Cleaning Systems, Stratus Building Solutions, Jani-King, City Wide, Office Pride, ServiceMaster Clean, Bonus Building Care, Buildingstars, SERVPRO, Duraclean, CleanNet, System4.
- Residential maid / housekeeping services, restoration-only firms, staffing agencies, construction-only cleanup, and companies over 100 employees or national facility-service groups.

**Finding the buyer:** with settings `owner_source: website` (default while Apollo is on the trial plan, which blocks people search), the prospector reads each company's website for the owner's name and a published email (see `lead-prospector`, Website owner research). Small cleaning companies usually name the owner on their About page and print an office or owner email on Contact.

**Buyer titles:** Owner, Co-Owner, Founder, President, CEO, General Manager, Director of Operations, Operations Manager, Director of Sales, Business Development Manager.

**Lead score (0–100) for contractors**
| Factor | Points |
|---|---|
| Independent commercial cleaner, not franchise or residential | 0–25 |
| 5–100 employees in the metro | 0–15 |
| Owner/president reachable (published email or direct phone) | 0–20 |
| Trigger: hiring sales/estimator/account manager, new location, growing headcount, commercial niche on site (medical, schools, offices), weak web presence or few reviews | 0–25 |
| Website shows commercial accounts they serve (lets us build their Contract Map) | 0–15 |

Record the niche and example account types from their website in the lead file: the outreach and the Contract Map use them.
