#!/usr/bin/env python3
"""Create (or find) a GHL opportunity for a contact, through the HighLevel REST API.

The HighLevel MCP server has no tool to create opportunities, so this replaces
the "tag added -> create opportunity" workflow. It is idempotent: if the contact
already has an opportunity in the pipeline, that one is returned unchanged.

Usage:
  ghl_opportunity.py --location <id> --pipeline-name "<name>" --contact <contactId>
                     --name "<opportunity name>" [--stage "New Lead"] [--value 0]

Token: env GHL_PIT_TOKEN (Private Integration Token). In a Claude cloud session
the network proxy injects it, so the variable may be left unset there.
Prints JSON: {"created": bool, "opportunity_id", "pipeline_id", "stage_id", "stage"}.
"""
import argparse
import json
import os
import ssl
import sys
import urllib.parse
import urllib.request

BASE = "https://services.leadconnectorhq.com"


def call(method, path, body=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    token = os.environ.get("GHL_PIT_TOKEN") or "proxy-injected"
    req = urllib.request.Request(url, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Version": "2021-07-28",
        "Accept": "application/json",
        "User-Agent": "cleaning-pipeline/0.1",
        "Content-Type": "application/json",
    }, data=json.dumps(body).encode() if body is not None else None)
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"GHL {method} {path} failed: {e.code} {e.read().decode()[:400]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--location", required=True)
    ap.add_argument("--pipeline-name", required=True)
    ap.add_argument("--contact", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--stage", default="New Lead")
    ap.add_argument("--value", type=float, default=0)
    a = ap.parse_args()

    pipes = call("GET", "/opportunities/pipelines", params={"locationId": a.location})["pipelines"]
    pipe = next((p for p in pipes if p["name"] == a.pipeline_name), None)
    if not pipe:
        sys.exit(f"No pipeline named {a.pipeline_name!r} in this location")
    stage = next((s for s in pipe["stages"] if s["name"] == a.stage), None)
    if not stage:
        sys.exit(f"No stage named {a.stage!r} in {a.pipeline_name!r}")

    found = call("GET", "/opportunities/search", params={
        "location_id": a.location, "pipeline_id": pipe["id"], "contact_id": a.contact})
    for o in found.get("opportunities", []):
        if o.get("contactId", o.get("contact", {}).get("id")) == a.contact:
            cur = next((s["name"] for s in pipe["stages"] if s["id"] == o.get("pipelineStageId")), None)
            print(json.dumps({"created": False, "opportunity_id": o["id"], "pipeline_id": pipe["id"],
                              "stage_id": o.get("pipelineStageId"), "stage": cur}))
            return

    opp = call("POST", "/opportunities/", body={
        "locationId": a.location, "pipelineId": pipe["id"], "pipelineStageId": stage["id"],
        "contactId": a.contact, "name": a.name, "status": "open", "monetaryValue": a.value,
    })["opportunity"]
    print(json.dumps({"created": True, "opportunity_id": opp["id"], "pipeline_id": pipe["id"],
                      "stage_id": stage["id"], "stage": stage["name"]}))


if __name__ == "__main__":
    main()
