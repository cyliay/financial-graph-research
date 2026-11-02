// Loads TRANSFER relationships from /import/transactions_full.csv.
// Needs Account nodes and the account_key_unique constraint to exist first.
// Safe to re-run: existing transfers are skipped.
//
// Run from the project root (PowerShell). Don't pipe it in: Windows PowerShell
// adds a BOM that cypher-shell rejects. Copy the file in and use -f instead:
//   docker cp neo4j/full_5m/02_load_transfers.cypher financial-neo4j-full:/tmp/
//   docker exec financial-neo4j-full sh -c 'cypher-shell -u neo4j -p "${NEO4J_AUTH#neo4j/}" -f /tmp/02_load_transfers.cypher'

CREATE CONSTRAINT transfer_id_unique IF NOT EXISTS
FOR ()-[t:TRANSFER]-() REQUIRE t.transaction_id IS UNIQUE;

LOAD CSV WITH HEADERS FROM 'file:///transactions_full.csv' AS row
CALL (row) {
  MATCH (sender:Account   {account_key: row.from_bank + ':' + row.from_account})
  MATCH (receiver:Account {account_key: row.to_bank   + ':' + row.to_account})
  MERGE (sender)-[t:TRANSFER {transaction_id: toInteger(row.transaction_id)}]->(receiver)
  ON CREATE SET
    t.transaction_time   = localdatetime(replace(replace(row.timestamp, '/', '-'), ' ', 'T')),
    t.amount_received    = toFloat(row.amount_received),
    t.receiving_currency = row.receiving_currency,
    t.amount_paid        = toFloat(row.amount_paid),
    t.payment_currency   = row.payment_currency,
    t.payment_format     = row.payment_format,
    t.is_laundering      = row.is_laundering = '1'
} IN TRANSACTIONS OF 10000 ROWS;

// Expect 5078345
MATCH ()-[t:TRANSFER]->() RETURN count(t) AS transfers;
