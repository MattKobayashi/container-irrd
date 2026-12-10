#!/usr/bin/env sh
# cd /opt/irrexplorer/frontend/ || exit
# /opt/irrexplorer/.venv/bin/poetry run npx update-browserslist-db@latest
IRREXPLORER_DIR="${IRREXPLORER_DIR:-/opt/irrexplorer}"
cd "${IRREXPLORER_DIR}" || exit
"${IRREXPLORER_DIR}/.venv/bin/poetry" run python3 init-irrexplorer.py \
&& "${IRREXPLORER_DIR}/.venv/bin/poetry" run frontend-install \
&& "${IRREXPLORER_DIR}/.venv/bin/poetry" run frontend-build \
&& "${IRREXPLORER_DIR}/.venv/bin/poetry" run alembic upgrade head
