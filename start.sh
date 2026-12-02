#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec "${KNIFEFIELD_PYTHON:-python3}" -m knifefield.web
