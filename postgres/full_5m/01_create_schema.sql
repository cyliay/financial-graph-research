-- Schema for the full dataset (database financial_network_full).
-- Same as postgres/baseline_100k/01_create_schema.sql except the amount columns: NUMERIC(20,6)
-- instead of NUMERIC(18,2), so Bitcoin amounts (6 decimals) are not rounded
-- and Postgres holds the same values as Neo4j. Largest amount is ~1.05e12.
-- Run through postgres/full_5m/run_import.sh, not on its own.

CREATE TABLE transactions (
    transaction_id BIGINT PRIMARY KEY,
    transaction_time TIMESTAMP NOT NULL,
    from_bank TEXT NOT NULL,
    from_account TEXT NOT NULL,
    to_bank TEXT NOT NULL,
    to_account TEXT NOT NULL,
    amount_received NUMERIC(20,6),
    receiving_currency TEXT,
    amount_paid NUMERIC(20,6),
    payment_currency TEXT,
    payment_format TEXT,
    is_laundering BOOLEAN NOT NULL
);
