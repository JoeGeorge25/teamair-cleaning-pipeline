---
# Copy to <project>/.claude/cleaning-pipeline.local.md and fill in. Keep it out of git.
company_name: ""                 # e.g. "Brightline Commercial Cleaning"
sender_name: ""                  # who signs outreach, e.g. "Jordan Lee, Owner"
sender_title: ""
phone: ""
website: ""
service_area: ""                 # e.g. "Austin, TX"
service_radius_miles: 25
segments: [office, medical, school, warehouse, property-mgmt]   # target segments
min_sqft: 5000
max_sqft: 150000

# Pricing (required; the estimator will ask if blank)
wage: null                       # base hourly wage, e.g. 17.50
burden_pct: null                 # payroll taxes, comp, benefits, e.g. 22
supplies_pct: 5
equipment_pct: 3
overhead_pct: null               # e.g. 12
target_margin_pct: null          # margin on price, e.g. 20
supplies_included: true          # paper, liners, soap
payment_terms: "Net 30"

# Optional: your measured production rates override the defaults (sq ft per hour)
custom_rates: {}                 # e.g. {open_office: 3800, medical_exam: 1600}

# Proof points: only facts listed here may appear in outreach and proposals
insurance: ""                    # e.g. "$2M general liability, workers' comp, bonded"
certifications: []               # e.g. ["ISSA CIMS", "OSHA BBP trained staff"]
years_in_business: null
differentiators: []              # e.g. ["Same crew every night", "Photo-verified checklists"]
references: []                   # client names you have permission to cite

# GoHighLevel
ghl_pipeline_name: "Commercial Cleaning"
---

# Notes for the agents

Add anything the agents should know: union rules, preferred chemicals, services you do not offer, accounts you will not bid on.
