# Pricing Model

`scripts/estimate.py` implements this model. Use it for every number.

## Cost build-up (per visit)

1. **Hours** = Σ(area sq ft ÷ production rate) + Σ(fixtures × minutes ÷ 60) + Σ(tasks minutes ÷ 60)
2. **Loaded wage** = wage × (1 + burden %). Burden covers payroll taxes, workers' comp, unemployment insurance and benefits; 18–30% is typical.
3. **Labor cost** = hours × loaded wage
4. **Direct cost** = labor × (1 + supplies % + equipment %). Supplies 3–8%, equipment 2–5%.
5. **Total cost** = direct × (1 + overhead %). Overhead 8–18% (admin, insurance, vehicles, supervision, software).
6. **Price** = total cost ÷ (1 − target margin). Margin 15–30% depending on market and contract size.
7. **Monthly** = price per visit × visits per week × 4.33.

## Sanity checks before a bid goes out

| Check | Healthy range | If outside |
|---|---|---|
| Billed rate per labor hour | 1.6–2.2 × base wage | Recheck rates and margin |
| Price per sq ft per month (office, 5x/wk) | roughly $0.12–$0.30 | Recheck sq ft and production rates |
| Hours per visit vs. crew shift | fits whole shifts (e.g. 4 h, 8 h) | Re-split crews or adjust scope |
| Gross profit per month | positive after supervision time | Add supervision to overhead |

Price per sq ft varies widely by region and wages; treat the range as a flag, not a target. Never lower production-rate assumptions to hit a client's budget: reduce frequency or scope instead and show the trade-off.

## Periodic services (price per job)

| Service | Typical price basis |
|---|---|
| Strip & wax VCT | $0.25–$0.50 per sq ft |
| Scrub & recoat | $0.12–$0.25 per sq ft |
| Carpet hot-water extraction | $0.12–$0.30 per sq ft |
| Interior window washing | per pane or per hour |
| High dusting | per hour |
| Post-construction clean | $0.15–$0.50 per sq ft by phase |

## Bid options

Offer three options when the client's budget is unknown:

- **Essential:** reduced frequency (e.g. 3x/week) with daily restrooms and trash.
- **Recommended:** the scope the walkthrough supports.
- **Premium:** recommended plus day porter hours or quarterly periodic work.

Run the calculator once per option and save each as `pipeline/estimates/<slug>-<option>.json`.

## Contract terms to state in every bid

Price valid 30 days; monthly billing net-15 or net-30; annual term with 30-day termination for convenience; annual price review tied to wage changes; supplies included or excluded (state which, including paper and liners); periodic work billed separately.
