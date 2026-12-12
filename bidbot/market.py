"""순위 조회·입찰 변경 연결부와 시뮬레이터.

실제 운영에서는
  RankSource = 검색 결과 페이지를 PC·모바일로 한 번씩 받아 광고 영역에서 우리 소재의 순위를 읽는 파서
  BidWriter  = 광고 관리 화면에서 입찰가를 바꾸는 브라우저 자동화
가 붙는다. 이 저장소에는 두 부분을 넣지 않았고, 같은 인터페이스를 따르는 시뮬레이터로 대신한다.
"""
from __future__ import annotations

import random
from typing import Protocol


class RankSource(Protocol):
    def ranks(self, channel: str) -> dict[str, int | None]: ...   # 상품명 → 순위(미노출 None)


class BidWriter(Protocol):
    def current_bid(self, product: str, channel: str) -> int: ...
    def set_bid(self, product: str, channel: str, bid: int) -> None: ...


class SimulatedMarket:
    """경쟁 소재 입찰가가 매 회차 조금씩 흔들리는 가상 지면. 노출 칸(slots)을 벗어나면 미노출."""

    def __init__(self, ours: dict[str, dict[str, int]], competitors: int = 9, slots: int = 8,
                 base: dict[str, int] | None = None, volatility: float = 0.06, seed: int = 1):
        self.rng = random.Random(seed)
        self.slots, self.vol = slots, volatility
        self.bids = {p: dict(b) for p, b in ours.items()}
        base = base or {"PC": 9000, "MO": 14000}
        self.rivals = {ch: [int(base[ch] * self.rng.uniform(0.4, 1.8)) for _ in range(competitors)] for ch in ("PC", "MO")}

    def tick(self) -> None:
        for ch, arr in self.rivals.items():
            self.rivals[ch] = [max(500, int(b * self.rng.uniform(1 - self.vol, 1 + self.vol))) for b in arr]

    def ranks(self, channel: str) -> dict[str, int | None]:
        out = {}
        for p, b in self.bids.items():
            others = self.rivals[channel] + [x[channel] for q, x in self.bids.items() if q != p]
            r = 1 + sum(o > b[channel] for o in others)
            out[p] = r if r <= self.slots else None
        return out

    def current_bid(self, product: str, channel: str) -> int:
        return self.bids[product][channel]

    def set_bid(self, product: str, channel: str, bid: int) -> None:
        self.bids[product][channel] = bid
