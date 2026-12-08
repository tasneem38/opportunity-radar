import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db.postgres_client import db

print(f"PostgreSQL connected: {db.is_connected}")
stocks = db.get_all_stocks()
print(f"Stocks count: {len(stocks)}")

signals = db.get_top_signals(limit=20)
print(f"Signals count: {len(signals)}")
for s in signals:
    print(f" - Signal: {s.get('signal_summary')} (Score: {s.get('conviction_score')})")
