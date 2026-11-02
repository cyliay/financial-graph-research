-- Indexes for following transfers out of / into an account.
-- Without these, every hop in a path query is a full table scan,
-- which would make the Postgres vs Neo4j comparison unfair.

CREATE INDEX IF NOT EXISTS transactions_from_idx
    ON transactions (from_bank, from_account, to_bank, to_account);

CREATE INDEX IF NOT EXISTS transactions_to_idx
    ON transactions (to_bank, to_account, from_bank, from_account);

ANALYZE transactions;
