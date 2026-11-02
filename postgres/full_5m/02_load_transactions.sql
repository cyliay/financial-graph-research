-- Streams data/transactions_full.csv from psql's stdin into transactions.
-- Same COPY column list and parsing as postgres/baseline_100k/03_load_transactions.sql.
-- Run through postgres/full_5m/run_import.sh, not on its own.

-- Indexes are built after the load (faster than maintaining them row by row).
SET maintenance_work_mem = '512MB';

\copy transactions (transaction_id, transaction_time, from_bank, from_account, to_bank, to_account, amount_received, receiving_currency, amount_paid, payment_currency, payment_format, is_laundering) FROM pstdin WITH (FORMAT csv, HEADER true)
