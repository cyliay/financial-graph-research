#!/usr/bin/env bash
# Imports data/transactions_full.csv into a separate database, financial_network_full.
# The 100k database (financial_network) is not touched.
#
# Schema, load and indexes run as ONE transaction (--single-transaction):
# either all 5,078,345 rows and both indexes land, or nothing does.
# Indexes come from the unchanged postgres/baseline_100k/02_create_indexes.sql.
#
# Run from the repo root (Git Bash):  bash postgres/full_5m/run_import.sh
set -euo pipefail
# Stop Git Bash on Windows from rewriting container paths like /tmp/... into C:/...
export MSYS_NO_PATHCONV=1

CONTAINER=financial-postgres
DB=financial_network_full
PSQL=(docker exec -i "$CONTAINER" psql -U research -v ON_ERROR_STOP=1)

if [ "$("${PSQL[@]}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB'")" = "1" ]; then
    echo "Database $DB already exists. Drop it first to re-import:" >&2
    echo "  docker exec $CONTAINER dropdb -U research $DB" >&2
    exit 1
fi

"${PSQL[@]}" -d postgres -c "CREATE DATABASE $DB"

for f in postgres/full_5m/01_create_schema.sql postgres/full_5m/02_load_transactions.sql postgres/baseline_100k/02_create_indexes.sql; do
    docker cp "$f" "$CONTAINER:/tmp/full_$(basename "$f")"
done

"${PSQL[@]}" -d "$DB" --single-transaction \
    -f /tmp/full_01_create_schema.sql \
    -f /tmp/full_02_load_transactions.sql \
    -f /tmp/full_02_create_indexes.sql \
    < data/transactions_full.csv
