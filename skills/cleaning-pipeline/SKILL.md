---
name: cleaning-pipeline
description: Run the commercial cleaning contractor pipeline (setup, prospect, outreach, estimate, proposal, onboard, operate, status) by delegating each stage to its subagent and syncing GoHighLevel. Use when the user runs /cleaning-pipeline or asks to "run the cleaning pipeline", "move this lead to the next stage", or "show my cleaning pipeline status".
argument-hint: <setup|prospect|outreach|estimate|proposal|onboard|operate|status|run> [company or criteria]
allowed-tools: Read, Write, Edit, Glob, Grep, Bash(python3:*), Bash(mkdir:*), Bash(ls:*), Task, AskUserQuestion
---

# Cleaning Pipeline Orchestrator

Run one stage of the commercial cleaning pipeline, or chain stages, by delegating to the plugin's subagents. Arguments: `$ARGUMENTS`

## Stage → agent

| Stage | Agent | Needs first |
|---|---|---|
| `setup` | (this skill) | — |
| `prospect <criteria>` | `lead-prospector` | settings |
| `outreach <company>` | `outreach-writer` | `pipeline/leads/<slug>.md` |
| `estimate <company> <walkthrough notes>` | `cleaning-estimator` | walkthrough notes or data |
| `proposal <company>` | `proposal-writer` | `pipeline/estimates/<slug>*.json` |
| `onboard <company> <option> <start date>` | `onboarding-coordinator` | proposal, win confirmed by user |
| `operate <company> <schedule/inspection/issue/hours> ...` | `operations-manager` | `pipeline/clients/<slug>/` |
| `status [company]` | (this skill) | — |
| `run <criteria>` | prospect → outreach | settings |

## Steps

1. **Parse** the first word of the arguments as the stage. If none is given or it is unknown, show the stage table and ask which stage to run.
2. **Check settings.** Unless the stage is `setup`, read `.claude/cleaning-pipeline.local.md`. If it is missing, run setup first.
3. **Check prerequisites** from the table. If one is missing, say which stage must run first and offer to run it.
4. **Delegate** with the Task tool to the stage's agent (subagent types `cleaning-pipeline:<agent>`). Pass: the company or criteria, the full user-supplied details (walkthrough notes, inspection notes, win details), the slug, and the paths of existing files. Run independent companies in parallel (one agent call each, in the same message).
5. **Report** the agent's result to the user in a short summary: files created, GHL changes, items awaiting the user (approvals, `[CONFIRM]` items, messages to send). End with the suggested next stage command.

Stages the user owns (Contacted, Walkthrough Scheduled, Won, Lost) move only on the user's word: when the user says so, update the GHL opportunity stage or status, add the matching `stage-` tag, and add a line to `pipeline/activity.md`, nothing else.

## `setup`

1. If `.claude/cleaning-pipeline.local.md` exists, show it and ask what to change.
2. Otherwise copy `${CLAUDE_PLUGIN_ROOT}/examples/cleaning-pipeline.local.md` to `.claude/cleaning-pipeline.local.md` and ask the user for the required values (company name, service area and radius, wage, burden, overhead, target margin, segments, sender name). Use AskUserQuestion for choices and plain questions for numbers. Never fill in rates yourself.
3. Ensure `.claude/*.local.md` is in the project's `.gitignore`.
4. Check GoHighLevel: list the `ghl` tools; if none are available, explain that `GHL_PIT_TOKEN` must be set (see the plugin README) and that the pipeline still works with local files only. If available, fetch pipelines and confirm the pipeline named in settings exists with the stages in `${CLAUDE_PLUGIN_ROOT}/skills/commercial-cleaning-ops/references/ghl-data-model.md`; list any missing stages for the user to create in the GHL UI. Remind the user that the GHL workflow "Tag added `cleaning-lead` → Create opportunity in this pipeline at New Lead" must exist, since HighLevel's MCP server cannot create opportunities.
5. Check Apollo.io: confirm the Apollo tools are available; if not, tell the user to connect Apollo.io in their Claude connector settings.

## `status`

Read `pipeline/` (including `activity.md` and `next-actions.md`) and, if available, GHL opportunities in the pipeline (`opportunities_search-opportunity`). Show a table: Company | Stage | Value (ACV) | Last activity | Next action. Highlight stalled leads (no activity in 14 days) and open tasks. With a company argument, show that company's full history.

## Rules

- Draft-only: no stage sends email, SMS or sequences, or e-signs. The plugin's hook asks the user before any outbound or credit-spending tool call; do not try to work around it.
- Never fabricate company facts, rates, certifications or contact details.
- Load the `commercial-cleaning-ops` skill when answering cleaning questions directly without an agent.
