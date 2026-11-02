
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "HI-Small_Trans.csv"
OUTPUT = ROOT / "data" / "transactions_100k.csv"

COLUMNS = [
    "transaction_id",
    "timestamp",
    "from_bank",
    "from_account",
    "to_bank",
    "to_account",
    "amount_received",
    "receiving_currency",
    "amount_paid",
    "payment_currency",
    "payment_format",
    "is_laundering",
]

LIMIT = 100_000

def main():
    with SOURCE.open("r", encoding="utf-8-sig", newline="") as src:
        reader = csv.reader(src)
        header = next(reader)

        if len(header) != 11:
            raise ValueError(f"Expected 11 columns, got {len(header)}")

        with OUTPUT.open("w", encoding="utf-8", newline="") as dst:
            writer = csv.writer(dst)
            writer.writerow(COLUMNS)

            count = 0
            for transaction_id, row in enumerate(reader, start=1):
                if count >= LIMIT:
                    break

                if len(row) != 11:
                    raise ValueError(
                        f"Invalid row {transaction_id}: {len(row)} columns"
                    )

                writer.writerow([transaction_id, *row])
                count += 1

    print(f"Prepared {count:,} transactions")
    print(f"Output: {OUTPUT}")

if __name__ == "__main__":
    main()
