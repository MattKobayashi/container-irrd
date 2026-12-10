#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
COMPOSE_FILE="${SCRIPT_DIR}/docker-compose.yaml"

cleanup() {
  docker compose -f "${COMPOSE_FILE}" down -v --remove-orphans || true
}
trap cleanup EXIT

echo "Building and starting the stack in the background..."
docker compose -f "${COMPOSE_FILE}" up --detach --build

echo "Waiting for the initial connection test to finish..."
docker compose -f "${COMPOSE_FILE}" wait connection_test

echo "Verifying s6 services, file permissions, and supercronic config inside irrd container..."
docker compose -f "${COMPOSE_FILE}" exec -T irrd sh -eu -c '
  for svc in svc-irrd svc-irrexplorer svc-supercronic; do
    status=$(/command/s6-svstat "/run/service/${svc}")
    echo "${svc}: ${status}"
    case "${status}" in
      up\ *) ;;
      *) echo "Service ${svc} is not up: ${status}" >&2; exit 1 ;;
    esac
  done

  env_mode=$(stat -c "%a" /opt/irrexplorer/.env)
  cron_mode=$(stat -c "%a" /opt/irrexplorer/cron/import-data)
  test "${env_mode}" = "600"
  test "${cron_mode}" = "600"

  /usr/local/bin/supercronic -test /opt/irrexplorer/cron/import-data
'

docker compose -f "${COMPOSE_FILE}" exec -T --user irrexplorer --workdir /opt/irrexplorer irrd \
  /opt/irrexplorer/.venv/bin/poetry run python3 -c \
  'import irrexplorer.settings; ep = irrexplorer.settings.config("IRRD_ENDPOINT"); assert ep == "http://irrd:8080/graphql/", ep'

echo "Restarting irrd container against existing PostgreSQL and Redis volumes..."
docker compose -f "${COMPOSE_FILE}" restart irrd

echo "Re-running connection_test after restart to verify idempotency..."
docker compose -f "${COMPOSE_FILE}" run --rm connection_test

echo "Verifying s6 services remain up after restart..."
docker compose -f "${COMPOSE_FILE}" exec -T irrd sh -eu -c '
  for svc in svc-irrd svc-irrexplorer svc-supercronic; do
    status=$(/command/s6-svstat "/run/service/${svc}")
    echo "${svc} (post-restart): ${status}"
    case "${status}" in
      up\ *) ;;
      *) echo "Service ${svc} is not up after restart: ${status}" >&2; exit 1 ;;
    esac
  done
'

echo "Lifecycle and idempotency tests passed."
