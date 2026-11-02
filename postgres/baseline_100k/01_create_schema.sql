
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id BIGINT PRIMARY KEY,
    transaction_time TIMESTAMP NOT NULL,
    from_bank TEXT NOT NULL,
    from_account TEXT NOT NULL,
    to_bank TEXT NOT NULL,
    to_account TEXT NOT NULL,
    amount_received NUMERIC(18,2),
    receiving_currency TEXT,
    amount_paid NUMERIC(18,2),
    payment_currency TEXT,
    payment_format TEXT,
    is_laundering BOOLEAN NOT NULL
);
