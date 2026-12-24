#!/bin/sh
# First start: load the workflows and the made-up demo credentials. Later starts go straight to n8n.
set -e
if [ ! -f /home/node/.n8n/.demo-ready ]; then
  mkdir -p /tmp/workflows
  # In the demo, only Layla (U0DEMO01) may approve replies.
  for f in /demo/workflows/*.json; do
    sed '/"name": "approver_ids"/{n;s/"value": ""/"value": "U0DEMO01"/}' "$f" > "/tmp/workflows/$(basename "$f")"
  done
  n8n import:credentials --input=/demo/simulator/demo-credentials.json
  n8n import:workflow --separate --input=/tmp/workflows
  for id in salesDesk00Setup salesDesk05Error salesDesk02Leads salesDesk01Intak salesDesk03Watch salesDesk04Daily; do
    n8n publish:workflow --id="$id"
  done
  touch /home/node/.n8n/.demo-ready
fi
exec n8n start
