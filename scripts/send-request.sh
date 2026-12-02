#!/usr/bin/env bash
# Send a customer request to dispytchr, like a form would. Local app by default.
#
#   scripts/send-request.sh alice@example.com             # local app, without newsletter consent
#   scripts/send-request.sh --consent alice@example.com   # with newsletter consent
#   scripts/send-request.sh --prod alice@example.com      # production, at PROD_URL
#
# SOURCE (default example-signup) and ORIGIN (default https://www.example.org) pick the source
# and the page it comes from: ORIGIN must be allowed for SOURCE, or the answer is 403.
# PORT (default 8000) is the local app's port. PROD_URL is the production API, with no
# trailing slash. Set them in `.env` for your own deployment.
# In production, the request is real: it is stored and its actions run (emails included).
# A source allows a few requests per IP in a time window: after that, the answer is 429.
set -euo pipefail

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }
consent=false
prod=false
while [[ $# -gt 0 ]]; do
    case $1 in
        -h | --help) usage; exit 0 ;;
        --consent) consent=true; shift ;;
        --prod) prod=true; shift ;;
        -*) usage >&2; exit 2 ;;
        *) break ;;
    esac
done
if [[ $# -ne 1 ]]; then
    usage >&2
    exit 2
fi

if [[ $prod == true ]]; then
    base_url="${PROD_URL:?set PROD_URL to the production API, for example in .env}"
else
    base_url="http://localhost:${PORT:-8000}"
fi
url="${base_url}/sources/${SOURCE:-example-signup}/requests"
echo "POST $url" >&2

# Built by Python so that any address gives valid JSON, quotes included.
body=$(python3 -c 'import json, sys; print(json.dumps({"email": sys.argv[1], "newsletter_consent": sys.argv[2] == "true"}))' "$1" "$consent")

curl --silent --show-error --write-out '\nHTTP %{http_code}\n' \
    --request POST "$url" \
    --header "Origin: ${ORIGIN:-https://www.example.org}" \
    --header 'Content-Type: application/json' \
    --data "$body"
