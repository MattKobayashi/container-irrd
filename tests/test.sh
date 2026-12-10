#!/usr/bin/env bash
set -euo pipefail

timeout=300
interval=10
end=$((SECONDS+timeout))

apt-get update
apt-get install --no-install-recommends --yes curl netcat-openbsd

echo "Waiting for IRRd to be ready at http://irrd:8080/v1/status ..."
until status_response=$(curl -fsSLX GET http://irrd:8080/v1/status 2>/dev/null) \
  && grep -q "Listening on" <<< "${status_response}"; do
  if (( SECONDS >= end )); then
    echo "IRRd not ready within ${timeout}s" >&2
    exit 1
  fi
  echo "IRRd not ready yet; retrying in ${interval}s..."
  sleep ${interval}
done
echo "IRRd is ready."

echo "Checking IRRd WHOIS on irrd:43 ..."
whois_response=$(printf '!v\n!q\n' | nc -w 5 irrd 43)
if ! grep -q "IRRd -- version" <<< "${whois_response}"; then
  echo "Unexpected IRRd WHOIS response: ${whois_response}" >&2
  exit 1
fi
echo "IRRd WHOIS is ready."

echo "Checking IRRd GraphQL at http://irrd:8080/graphql/ ..."
graphql_response=$(curl -fsSLX POST http://irrd:8080/graphql/ \
  -H "Content-Type: application/json" \
  -d '{"query":"{ databaseStatus { source } }"}')
if ! grep -q '"databaseStatus"' <<< "${graphql_response}"; then
  echo "Unexpected IRRd GraphQL response: ${graphql_response}" >&2
  exit 1
fi
echo "IRRd GraphQL is ready."

echo "Waiting for IRR Explorer to be ready at http://irrd:8000/ ..."
until irrexplorer_html=$(curl -fsSLX GET http://irrd:8000/ 2>/dev/null) \
  && grep -q "<title>IRR explorer</title>" <<< "${irrexplorer_html}"; do
  if (( SECONDS >= end )); then
    echo "IRR Explorer not ready within ${timeout}s" >&2
    exit 1
  fi
  echo "IRR Explorer not ready yet; retrying in ${interval}s..."
  sleep ${interval}
done
echo "IRR Explorer is ready."

echo "Checking IRR Explorer metadata API at http://irrd:8000/api/metadata/ ..."
metadata_response=$(curl -fsSLX GET http://irrd:8000/api/metadata/)
if ! grep -q '"last_update"' <<< "${metadata_response}" || ! grep -q '"importer"' <<< "${metadata_response}"; then
  echo "Unexpected IRR Explorer metadata response: ${metadata_response}" >&2
  exit 1
fi
echo "IRR Explorer metadata API is ready."

echo "Checking IRR Explorer query APIs at http://irrd:8000/api/ ..."
clean_query_response=$(curl -fsSLX GET http://irrd:8000/api/clean_query/AS64512)
if ! grep -q '"AS64512"' <<< "${clean_query_response}"; then
  echo "Unexpected IRR Explorer clean_query response: ${clean_query_response}" >&2
  exit 1
fi

asn_response=$(curl -fsSLX GET http://irrd:8000/api/prefixes/asn/AS64512)
if ! grep -q '"directOrigin"' <<< "${asn_response}"; then
  echo "Unexpected IRR Explorer ASN summary response: ${asn_response}" >&2
  exit 1
fi
echo "IRR Explorer APIs are ready."
