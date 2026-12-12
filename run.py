#!/usr/bin/env python3
"""시뮬레이터 위에서 봇을 N 사이클(5분 간격) 돌려 본다.

  python3 run.py                    # 48사이클(4시간), 사이클별 변경 내역 + 요약
  python3 run.py --cycles 120 --seed 3 --quiet
  python3 run.py --dry-run          # 계획만 남기고 입찰가는 바꾸지 않음
"""
import argparse
import collections
import datetime as dt
import json
import pathlib
import tempfile

from bidbot.history import History
from bidbot.market import SimulatedMarket
from bidbot.orchestrator import Orchestrator
from bidbot.product import Product

ROOT = pathlib.Path(__file__).parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=48)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--start", default="2026-01-15T10:00")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    products = [Product.from_dict(d) for d in json.loads((ROOT / "samples/products.json").read_text(encoding="utf-8"))]
    market = SimulatedMarket(json.loads((ROOT / "samples/start_bids.json").read_text(encoding="utf-8")), seed=a.seed)
    work = pathlib.Path(tempfile.mkdtemp(prefix="bidbot-"))
    bot = Orchestrator(products, market, market, History(work / "history.db"), work, dry_run=a.dry_run)

    now = dt.datetime.fromisoformat(a.start)
    hit = collections.Counter()
    total = collections.Counter()
    for i in range(a.cycles):
        market.tick()
        acts = bot.run_cycle(now)
        for x in acts:
            if x.label in ("OFF_HOURS",):
                continue
            total[(x.product, x.channel)] += 1
            mode = next(p.mode for p in products if p.name == x.product)
            ok = x.rank is not None and (x.rank <= x.target if mode == "exposure" else abs(x.rank - x.target) <= 1)
            hit[(x.product, x.channel)] += ok
        if not a.quiet:
            ch = [f"{x.product}/{x.channel} {x.rank or '-'}→{x.target} {x.label} {x.old_bid:,}→{x.new_bid:,}"
                  for x in acts if x.changed]
            print(f"{now:%H:%M}  " + (" | ".join(ch) if ch else "변경 없음"))
        now += dt.timedelta(minutes=5)

    print("\n[목표 ±1칸(노출형은 커트라인) 안에 있던 비율]")
    for k in sorted(total):
        print(f"  {k[0]} {k[1]}: {hit[k] / total[k] * 100:.0f}%  ({hit[k]}/{total[k]})")
    print("\n[적용된 전략]")
    for label, n in bot.h.label_counts():
        print(f"  {label:<26} {n}")
    unk = work / "unknown.jsonl"
    print(f"\n미분류 상황: {sum(1 for _ in unk.open()) if unk.exists() else 0}건  (기록: {unk})")


if __name__ == "__main__":
    main()
