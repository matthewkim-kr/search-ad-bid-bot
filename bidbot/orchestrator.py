"""한 사이클 = 관측 → 진단 → 계획 → 실행. 스케줄러가 5분마다 부른다.

안전장치
- 상한·하한: 어떤 전략이 나와도 입찰가는 상품별 [최소, 최대] 안
- 쿨다운: 같은 상품·채널은 마지막 변경 뒤 N분 동안 다시 바꾸지 않음
- 운영 시간 밖: 순위 추적을 멈추고 정해 둔 야간 입찰가로 고정
- dry-run 기본: 계획만 기록하고 실제 변경은 하지 않음
- 파일 락: 사이클이 겹쳐 돌지 않게
- 모든 판단은 SQLite 이력에 남고, 미분류 상황은 unknown.jsonl 로 따로 모은다
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import pathlib
from dataclasses import dataclass

from bidbot import strategy
from bidbot.history import History
from bidbot.market import BidWriter, RankSource
from bidbot.product import Product

CHANNELS = ("PC", "MO")


@dataclass
class Action:
    product: str
    channel: str
    rank: int | None
    target: int
    label: str
    old_bid: int
    new_bid: int
    reason: str

    @property
    def changed(self) -> bool:
        return self.new_bid != self.old_bid


class Orchestrator:
    def __init__(self, products: list[Product], ranks: RankSource, writer: BidWriter,
                 history: History, workdir: pathlib.Path, dry_run: bool = True):
        self.products, self.src, self.writer, self.h = products, ranks, writer, history
        self.work, self.dry = workdir, dry_run
        self.work.mkdir(parents=True, exist_ok=True)

    def plan(self, now: dt.datetime) -> list[Action]:
        observed = {ch: self.src.ranks(ch) for ch in CHANNELS}          # 관측: 채널마다 검색 1회
        actions = []
        for p in sorted(self.products, key=lambda x: x.name):
            for ch in CHANNELS:
                actions.append(self._plan_one(p, ch, observed[ch].get(p.name), now))
        return actions

    def _plan_one(self, p: Product, ch: str, rank: int | None, now: dt.datetime) -> Action:
        old = self.writer.current_bid(p.name, ch)
        target = p.effective_target(ch)
        if not p.is_active(now.strftime("%H:%M")):
            new = p.off_hours_bid[ch] if p.off_hours_bid else old
            return Action(p.name, ch, rank, target, "OFF_HOURS", old, new, "운영 시간 밖")
        if p.mode == "exposure" and rank is not None and rank <= target:
            return Action(p.name, ch, rank, target, "EXPOSURE_OK", old, old, "커트라인 안")
        last = self.h.last_change(p.name, ch)
        if last and now - last < dt.timedelta(minutes=p.cooldown_min):
            return Action(p.name, ch, rank, target, "COOLDOWN", old, old, f"쿨다운 {p.cooldown_min}분")
        label, amount, ctx = strategy.decide(p, ch, rank, target, self.h.recent(p.name, ch, now), old)
        if label == "UNCLASSIFIED":
            with (self.work / "unknown.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"at": now.isoformat(), "product": p.name, "channel": ch, "context": ctx},
                                   ensure_ascii=False) + "\n")
        sign = 1 if ctx["need_direction"] == "up" else -1 if ctx["need_direction"] == "down" else 0
        new = p.clamp(ch, old + sign * amount)
        reason = f"{amount:+,}원" if sign else "유지"
        if new != old + sign * amount:
            reason += " (상·하한에 걸림)"
        return Action(p.name, ch, rank, target, label, old, new, reason)

    def run_cycle(self, now: dt.datetime | None = None) -> list[Action]:
        now = now or dt.datetime.now()
        with open(self.work / "bot.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)   # 이미 돌고 있으면 예외로 끝낸다
            actions = self.plan(now)
            for a in actions:
                if a.changed and not self.dry:
                    self.writer.set_bid(a.product, a.channel, a.new_bid)
                self.h.record(now, a, self.dry)
        return actions
