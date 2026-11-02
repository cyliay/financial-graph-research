"""Build data/transactions_full.csv: every row of HI-Small_Trans.csv.

Reuses scripts/prepare_data.py unchanged (same columns, same transaction_id
numbering from 1), only lifting the 100k row limit and changing the output path.
The first 100,000 data rows are therefore identical to transactions_100k.csv.

Run from the repo root:
    .venv/Scripts/python.exe scripts/prepare_full_data.py
"""

import math

import prepare_data

prepare_data.LIMIT = math.inf
prepare_data.OUTPUT = prepare_data.ROOT / "data" / "transactions_full.csv"

if __name__ == "__main__":
    prepare_data.main()
