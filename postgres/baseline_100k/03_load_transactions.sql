-- Loads data/transactions_100k.csv into the transactions table.
-- Run after 01_create_schema.sql and 02_create_indexes.sql.
-- Not re-runnable: if rows are already loaded, COPY stops on the duplicate
-- primary key and loads nothing (the table is left unchanged).
--
-- Run from the project root (PowerShell):
--   docker cp data/transactions_100k.csv financial-postgres:/tmp/
--   docker cp postgres/baseline_100k/03_load_transactions.sql financial-postgres:/tmp/
--   docker exec financial-postgres psql -U research -d financial_network -v ON_ERROR_STOP=1 -f /tmp/03_load_transactions.sql
--
-- Server-side COPY reads the file inside the container; the research user is a superuser.
-- Timestamps like '2022/09/01 00:20' and is_laundering '0'/'1' are parsed by Postgres directly.

COPY transactions (
    transaction_id, transaction_time,
    from_bank, from_account, to_bank, to_account,
    amount_received, receiving_currency,
    amount_paid, payment_currency,
    payment_format, is_laundering
)
FROM '/tmp/transactions_100k.csv'
WITH (FORMAT csv, HEADER true);

ANALYZE transactions;

-- Expect 100000
SELECT count(*) AS transactions FROM transactions;
