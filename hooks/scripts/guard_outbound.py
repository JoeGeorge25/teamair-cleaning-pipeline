#!/usr/bin/env python3
"""PreToolUse guard for the cleaning-pipeline plugin.

Returns permissionDecision "ask" for Apollo.io / GoHighLevel tool calls that
send messages, enroll contacts, trigger workflows, delete records or spend
Apollo credits. Everything else passes through untouched (no output).
"""
import json
import re
import sys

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
            reason = "This Apollo.io enrichment spends credits. Approve to continue."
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
