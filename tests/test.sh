#!/usr/bin/env bash
set -euo pipefail

timeout=300
interval=10
end=$((SECONDS+timeout))

apt-get update
apt-get install --no-install-recommends --yes curl netcat-openbsd

wait_for_body() {
  local name="$1" url="$2" needle="$3" body
  until body=$(curl -fsSLX GET "${url}" 2>/dev/null) && grep -q "${needle}" <<< "${body}"; do
    if (( SECONDS >= end )); then
      echo "${name} not ready within ${timeout}s at ${url}" >&2
      echo "Last response: ${body:-<empty>}" >&2
      exit 1
    fi
    echo "${name} not ready yet; retrying in ${interval}s..."
    sleep ${interval}
  done
  echo "${name} is ready."
}

check_contains() {
  local name="$1" url="$2" needle="$3" body
  if ! body=$(curl -fsSLX GET "${url}"); then
    echo "Failed to fetch ${name} at ${url}" >&2
    exit 1
  fi
  if ! grep -q "${needle}" <<< "${body}"; then
    echo "Unexpected ${name} response at ${url}: ${body}" >&2
    exit 1
  fi
  echo "${name} is ready."
}

echo "Waiting for IRRd at http://irrd:8080/v1/status ..."
wait_for_body "IRRd" "http://irrd:8080/v1/status" "Listening on"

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

echo "Waiting for IRR Explorer at http://irrd:8000/ ..."
wait_for_body "IRR Explorer" "http://irrd:8000/" "<title>IRR explorer</title>"

echo "Checking IRR Explorer query parsing API ..."
check_contains "IRR Explorer clean_query API" \
  "http://irrd:8000/api/clean_query/AS64512" '"AS64512"'

echo "Checking IRR Explorer invalid-query handling ..."
invalid_status=$(curl -s -o /dev/null -w '%{http_code}' "http://irrd:8000/api/clean_query/AS-")
if [ "${invalid_status}" != "400" ]; then
  echo "Expected HTTP 400 for an invalid IRR Explorer query, got ${invalid_status}" >&2
  exit 1
fi
echo "IRR Explorer invalid-query handling is ready."

echo "All connection, protocol, and API checks passed."
