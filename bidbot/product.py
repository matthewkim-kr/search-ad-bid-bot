"""상품(광고 소재)별 입찰 설정."""
from __future__ import annotations

from dataclasses import dataclass, field

TIER_DEFAULTS = {"fine": 100, "1": 500, "2_3": 1000, "4plus": 2000, "missing": 3000}


@dataclass
class Product:
    name: str
    target_rank: dict[str, int]                 # {"PC": 3, "MO": 2}
    bid_min: dict[str, int]
    bid_max: dict[str, int]
    increments: dict[str, dict[str, int]] = field(default_factory=dict)   # 채널별 단계 금액
    target_offset: int = 1                      # 목표보다 N칸 위를 실제 기준으로 삼는다(밀려나도 목표 안)
    mode: str = "target"                        # target: 순위를 맞춘다 | exposure: 커트라인 안이면 유지
    exposure_cutoff: dict[str, int] = field(default_factory=lambda: {"PC": 6, "MO": 5})
    cooldown_min: int = 5
    active: tuple[str, str] | None = None       # ("09:30", "23:10"), 밖이면 off_hours_bid 로 고정
    off_hours_bid: dict[str, int] | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "Product":
        d = dict(d)
        if d.get("active"):
            d["active"] = tuple(d["active"])
        return cls(**d)

    def inc(self, channel: str, tier: str) -> int:
        return self.increments.get(channel, {}).get(tier, TIER_DEFAULTS[tier])

    def effective_target(self, channel: str) -> int:
        if self.mode == "exposure":
            return self.exposure_cutoff[channel]
        return max(1, self.target_rank[channel] - self.target_offset)

    def tier_by_gap(self, rank: int | None, target: int, channel: str) -> int:
        if rank is None:
            return self.inc(channel, "missing")
        gap = abs(rank - target)
        return self.inc(channel, "1" if gap <= 1 else "2_3" if gap <= 3 else "4plus")

    def clamp(self, channel: str, bid: int) -> int:
        return max(self.bid_min[channel], min(self.bid_max[channel], bid))

    def is_active(self, hhmm: str) -> bool:
        return not self.active or self.active[0] <= hhmm < self.active[1]
