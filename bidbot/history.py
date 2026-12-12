"""입찰 이력(SQLite). 전략이 '직전에 무엇을 했고 순위가 어떻게 움직였나'를 여기서 읽는다."""
from __future__ import annotations

import datetime as dt
import pathlib
import sqlite3

SCHEMA = """CREATE TABLE IF NOT EXISTS bids(
  id INTEGER PRIMARY KEY, at TEXT, product TEXT, channel TEXT, rank INTEGER, target INTEGER,
  label TEXT, old_bid INTEGER, new_bid INTEGER, changed INTEGER, dry_run INTEGER)"""


class History:
    def __init__(self, path: pathlib.Path | str = ":memory:", lookback_min: int = 60):
        self.db = sqlite3.connect(str(path))
        self.db.execute(SCHEMA)
        self.lookback = dt.timedelta(minutes=lookback_min)

    def record(self, at: dt.datetime, a, dry: bool) -> None:
        self.db.execute("INSERT INTO bids(at,product,channel,rank,target,label,old_bid,new_bid,changed,dry_run)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (at.isoformat(), a.product, a.channel, a.rank, a.target, a.label,
                         a.old_bid, a.new_bid, int(a.changed), int(dry)))
        self.db.commit()

    def recent(self, product: str, channel: str, now: dt.datetime, limit: int = 5) -> list[dict]:
        """최근 1시간의 실제 변경만. 최신이 앞."""
        rows = self.db.execute(
            "SELECT old_bid,new_bid,rank FROM bids WHERE product=? AND channel=? AND changed=1 AND dry_run=0"
            " AND at>=? ORDER BY id DESC LIMIT ?",
            (product, channel, (now - self.lookback).isoformat(), limit)).fetchall()
        return [{"direction": "up" if n > o else "down", "amount": abs(n - o), "prev_rank": r, "new_bid": n}
                for o, n, r in rows]

    def last_change(self, product: str, channel: str) -> dt.datetime | None:
        row = self.db.execute("SELECT at FROM bids WHERE product=? AND channel=? AND changed=1 AND dry_run=0"
                              " ORDER BY id DESC LIMIT 1", (product, channel)).fetchone()
        return dt.datetime.fromisoformat(row[0]) if row else None

    def label_counts(self) -> list[tuple[str, int]]:
        return self.db.execute("SELECT label, COUNT(*) FROM bids GROUP BY label ORDER BY 2 DESC").fetchall()
