// Creates one Account node per distinct bank:account in /import/transactions_100k.csv,
// covering both senders and receivers. Run before 02_load_transfers.cypher.
// Safe to re-run: existing accounts are skipped.
//
// The CSV must be in the container's /import folder (docker cp data/transactions_100k.csv financial-neo4j:/import/).
// Run from the project root (PowerShell):
//   docker cp neo4j/baseline_100k/01_load_accounts.cypher financial-neo4j:/tmp/
//   docker exec financial-neo4j sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" -f /tmp/01_load_accounts.cypher'

CREATE CONSTRAINT account_key_unique IF NOT EXISTS
FOR (a:Account) REQUIRE a.account_key IS UNIQUE;

LOAD CSV WITH HEADERS FROM 'file:///transactions_100k.csv' AS row
CALL (row) {
  UNWIND [row.from_bank + ':' + row.from_account,
          row.to_bank   + ':' + row.to_account] AS key
  MERGE (:Account {account_key: key})
} IN TRANSACTIONS OF 10000 ROWS;

// Expect 81352 for the 100k dataset
MATCH (a:Account) RETURN count(a) AS accounts;
