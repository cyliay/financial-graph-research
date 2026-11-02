// Creates one Account node per distinct bank:account in /import/transactions_full.csv,
// covering both senders and receivers. Run before 02_load_transfers.cypher.
// Safe to re-run: existing accounts are skipped.
//
// The financial-neo4j-full service mounts ./data read-only at /import, so no copy is needed.
// Run from the project root (PowerShell):
//   docker cp neo4j/full_5m/01_load_accounts.cypher financial-neo4j-full:/tmp/
//   docker exec financial-neo4j-full sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" -f /tmp/01_load_accounts.cypher'

CREATE CONSTRAINT account_key_unique IF NOT EXISTS
FOR (a:Account) REQUIRE a.account_key IS UNIQUE;

LOAD CSV WITH HEADERS FROM 'file:///transactions_full.csv' AS row
CALL (row) {
  UNWIND [row.from_bank + ':' + row.from_account,
          row.to_bank   + ':' + row.to_account] AS key
  MERGE (:Account {account_key: key})
} IN TRANSACTIONS OF 10000 ROWS;

// Expect 515088 for the full dataset
MATCH (a:Account) RETURN count(a) AS accounts;
