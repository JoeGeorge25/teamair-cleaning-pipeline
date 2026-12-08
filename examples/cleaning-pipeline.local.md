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

# Required in every cold email (CAN-SPAM): a valid physical postal address
mailing_address: ""              # e.g. "123 Main St, Suite 4, Austin, TX 78701"
sending_email: ""                # the warmed inbox Smartlead sends from, e.g. "jordan@brightline-mail.com"
proposal_email: ""   # main-domain address for proposals, contracts and warm replies (never the cold domain)

# GoHighLevel
ghl_pipeline_name: "Commercial Cleaning"
ghl_location_id: ""   # GHL sub-account Location ID (Settings > Business Profile); pass as locationId to ghl tools

# Market: facilities (you are the cleaner) | cleaning-contractors (TeamAir AI sells this pipeline to cleaners)
market: facilities
offer_file: ""                   # cleaning-contractors only; default skills/commercial-cleaning-ops/references/teamair-offer.md
sample_map_url: ""               # public link to a sample Contract Map (PDF), sent when a prospect asks for it
booking_link: ""                 # calendar link for walkthrough / demo calls (GHL calendar or Calendly)

# Compliance: casl (Canadian sender; strictest, default) | can-spam (US sender, US recipients only)
compliance: casl

# Automation
automation_mode: daily-approval  # daily-approval: batch waits for you | manual: run stages by hand
daily_lead_cap: 10               # new prospects added per weekday run
owner_source: website             # website (free: owners and published emails from company websites) | apollo (paid plan with people search)
apollo_match_published: false    # true = also run Apollo people_match on owners found on websites (spends credits)
auto_enrich: true                # reveal emails without asking, up to daily_lead_cap per day
monthly_enrich_budget: 220       # stop revealing once this many Apollo credits are used this month
target_segments_rotation: [medical, office, school, warehouse, property-mgmt]  # one segment per weekday

# Sending
sending_platform: smartlead      # smartlead | zoho-drafts
smartlead_plan: base             # base: CSV upload is the daily approval | pro: API + webhooks
smartlead_campaign: "Commercial Cleaning - Cold"
outbox_drive_folder: "Cleaning Pipeline/Smartlead Uploads"   # Google Drive folder for daily CSVs (leave blank to skip)
reply_source: zoho-via-zapier    # how replies are detected on Base: zoho-via-zapier | manual
zoho_account_id: ""               # Zoho Mail account id from Zapier (the sync stage reads replies with it)
---

# Notes for the agents

Add anything the agents should know: union rules, preferred chemicals, services you do not offer, accounts you will not bid on.
