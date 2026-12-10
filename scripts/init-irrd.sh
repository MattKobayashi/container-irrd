#!/usr/bin/env sh
IRRD_DIR="${IRRD_DIR:-/opt/irrd}"
cd "${IRRD_DIR}" || exit
"${IRRD_DIR}/.venv/bin/python3" init-irrd.py \
&& "${IRRD_DIR}/.venv/bin/irrd_database_upgrade" --config "${IRRD_DIR}/irrd.yaml"
