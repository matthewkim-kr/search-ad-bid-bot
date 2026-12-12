"""상황 라벨링 기반 입찰 폭 결정.

1) 지금 순위·목표·최근 조정 이력으로 상황(context)을 만든다.
2) config/strategies.json 의 전략을 위에서부터 평가해 처음 맞는 하나를 쓴다.
3) 어디에도 맞지 않으면 기본 단계 금액을 쓰고 '미분류'로 기록한다. 쌓인 미분류가 다음 규칙의 근거가 된다.
"""
from __future__ import annotations

import json
import pathlib

from bidbot.product import Product

ROOT = pathlib.Path(__file__).resolve().parent.parent
STRATEGIES = json.loads((ROOT / "config" / "strategies.json").read_text(encoding="utf-8"))["strategies"]


def build_context(p: Product, channel: str, rank: int | None, target: int,
                  history: list[dict], current_bid: int | None) -> dict:
    """history: 최근 조정 기록, 최신이 앞. 항목 = {direction, amount, prev_rank, new_bid}"""
    need = "up" if rank is None or rank > target else "down" if rank < target else "none"
    ctx = {
        "current_rank": rank, "target_rank": target, "need_direction": need,
        "rank_gap": abs(rank - target) if rank is not None else None,
        "no_history": not history,
        "last_direction": None, "last_amount": 0, "rank_change": None,
        "direction_flips": 0, "same_direction": 0, "bid_ratio": 0, "bid_floor_ratio": 999,
    }
    if not history:
        return ctx
    last = history[0]
    ctx["last_direction"], ctx["last_amount"] = last["direction"], last["amount"]
    if last["prev_rank"] is not None and rank is not None:
        ctx["rank_change"] = abs(last["prev_rank"] - rank)
    ctx["direction_flips"] = sum(history[i]["direction"] != history[i - 1]["direction"] for i in range(1, len(history)))
    same = 0
    for h in history:
        if h["direction"] != need:
            break
        same += 1
    ctx["same_direction"] = same
    bid = current_bid if current_bid is not None else last["new_bid"]
    ctx["bid_ratio"] = bid / p.bid_max[channel]
    ctx["bid_floor_ratio"] = bid / p.bid_min[channel]
    return ctx


def matches(cond: dict, ctx: dict) -> bool:
    for key, want in cond.items():
        for suf, ok in (("_gte", lambda a, b: a >= b), ("_lte", lambda a, b: a <= b), ("_eq", lambda a, b: a == b)):
            if key.endswith(suf):
                got = ctx.get(key[: -len(suf)])
                if got is None or not ok(got, want):
                    return False
                break
        else:
            if ctx.get(key) != want:
                return False
    return True


def _round100(x: int, fine: int) -> int:
    return (x // 100) * 100 or fine


def resolve(s: dict, p: Product, channel: str, ctx: dict) -> int:
    t, fine = s["increment_type"], p.inc(channel, "fine")
    last = ctx.get("last_amount") or fine
    if t == "none":
        return 0
    if t == "fine":
        return fine
    if t in ("1", "2_3", "4plus", "missing"):
        return p.inc(channel, t)
    if t == "default":
        return p.tier_by_gap(ctx["current_rank"], ctx["target_rank"], channel)
    if t == "half_of_last":
        return _round100(max(last // 2, fine), fine)
    if t == "double_last":
        cap = p.inc(channel, s["maximum"]) if s.get("maximum") else 2000
        return _round100(min(last * 2, cap), fine)
    if t == "add_step":
        tiers = [fine, p.inc(channel, "1"), p.inc(channel, "2_3"), p.inc(channel, "4plus")]
        idx = next((i for i, v in enumerate(tiers) if last <= v), len(tiers) - 1)
        out = tiers[min(idx + int(s.get("step_add", 1)), len(tiers) - 1)]
        return min(out, p.inc(channel, s["maximum"])) if s.get("maximum") else out
    return p.tier_by_gap(ctx["current_rank"], ctx["target_rank"], channel)


def decide(p: Product, channel: str, rank: int | None, target: int,
           history: list[dict], current_bid: int | None) -> tuple[str, int, dict]:
    """(라벨, 조정 금액, 상황) 을 돌려준다. 라벨이 UNCLASSIFIED 면 미분류."""
    ctx = build_context(p, channel, rank, target, history, current_bid)
    for s in STRATEGIES:
        if matches(s["conditions"], ctx):
            return s["label"], resolve(s, p, channel, ctx), ctx
    return "UNCLASSIFIED", p.tier_by_gap(rank, target, channel), ctx
