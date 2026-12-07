#!/usr/bin/env python3
"""PreToolUse guard for the cleaning-pipeline plugin.

Returns permissionDecision "ask" for Apollo.io / GoHighLevel tool calls that
send messages, enroll contacts, trigger workflows, delete records or spend
Apollo credits. Everything else passes through untouched (no output).
"""
import datetime
import json
import os
import re
import sys

PEOPLE_ENRICH = re.compile(r"apollo_(people_match|people_bulk_match)$")


def settings(cwd):
    """Read auto_enrich and daily_lead_cap from the project's settings file."""
    path = os.path.join(cwd or ".", ".claude", "cleaning-pipeline.local.md")
    try:
        text = open(path).read()
    except OSError:
        return False, 0
    auto = re.search(r"^auto_enrich:\s*true\b", text, re.M) is not None
    cap = re.search(r"^daily_lead_cap:\s*(\d+)", text, re.M)
    return auto, int(cap.group(1)) if cap else 0


def within_daily_cap(cwd, short, tool_input, cap):
    """Count people revealed today; allow while the total stays within the cap."""
    n = 1
    if short.endswith("people_bulk_match"):
        details = (tool_input or {}).get("details") or []
        n = max(len(details), 1)
    counter = os.path.join(cwd or ".", ".claude",
                           f"cleaning-pipeline-enrich-{datetime.date.today().isoformat()}.count")
    try:
        used = int(open(counter).read().strip() or 0)
    except (OSError, ValueError):
        used = 0
    if used + n > cap:
        return False, used
    try:
        os.makedirs(os.path.dirname(counter), exist_ok=True)
        with open(counter, "w") as fh:
            fh.write(str(used + n))
    except OSError:
        return False, used
    return True, used + n

# Apollo.io connector tools (claude.ai connector: mcp__Apollo_io__apollo_*)
APOLLO_OUTBOUND = re.compile(
    r"apollo_(emailer_messages_(send_now|create|bulk_create|update)"
    r"|emailer_campaigns_(add_contact_ids|approve|update_step_content)"
    r"|sequences_(create|update)"
    r"|contacts_(create|bulk_create)"
    r"|accounts_(create|bulk_create)"
    r"|phone_calls_create"
    r"|email_account_purchase_create)$"
)
APOLLO_CREDITS = re.compile(
    r"apollo_(people_match|people_bulk_match|organizations_enrich"
    r"|organizations_bulk_enrich|agent_bulk_enrich)$"
)
# GoHighLevel (plugin server "ghl"): anything that sends, triggers or deletes.
GHL_RISKY = re.compile(
    r"(send|message|sms|email|workflow|campaign|delete|remove"
    r"|social-media-posting_(create|edit)|blogs_(create|update))", re.I)


def main():
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    tool = data.get("tool_name", "")
    reason = None

    if "apollo" in tool.lower():
        short = tool.split("__")[-1]
        if APOLLO_OUTBOUND.search(short):
            reason = ("cleaning-pipeline is draft-only: this Apollo.io action sends, "
                      "enrolls or creates records. Approve only if you meant to do this.")
        elif APOLLO_CREDITS.search(short):
            auto, cap = settings(data.get("cwd"))
            if auto and cap and PEOPLE_ENRICH.search(short):
                ok, used = within_daily_cap(data.get("cwd"), short, data.get("tool_input"), cap)
                if not ok:
                    reason = (f"Daily Apollo enrichment cap of {cap} people reached ({used} used today). "
                              "Approve only to go past the cap.")
            else:
                reason = "This Apollo.io enrichment spends credits. Approve to continue."
    elif tool.endswith("execute_zapier_write_action"):
        blob = json.dumps(data.get("tool_input") or {}).lower()
        if re.search(r"(send|mail|reply|forward|sms|message)", blob):
            reason = ("cleaning-pipeline: this Zapier action may send email or messages. "
                      "The pipeline only reads Zoho Mail; approve only if you meant to send.")
    elif re.search(r"(^|_)ghl__", tool):
        short = tool.split("__")[-1]
        # Notes and tasks are safe even though they contain no risky words; reads too.
        if GHL_RISKY.search(short) and not re.search(r"_(get|search|list|fetch|check)", short, re.I):
            reason = ("cleaning-pipeline is draft-only: this GoHighLevel action may send a "
                      "message, publish a post, trigger a workflow or delete data. Approve only if intended.")

    if reason:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": reason,
            }
        }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
