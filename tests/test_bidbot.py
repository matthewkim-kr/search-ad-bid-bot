import datetime as dt
import pathlib
import tempfile
import unittest

from bidbot import strategy
from bidbot.history import History
from bidbot.market import SimulatedMarket
from bidbot.orchestrator import Orchestrator
from bidbot.product import Product

P = Product(name="X", target_rank={"PC": 3, "MO": 3}, bid_min={"PC": 1000, "MO": 1000},
            bid_max={"PC": 10000, "MO": 10000})


def hist(*moves):  # (direction, amount, prev_rank) 최신이 앞
    return [{"direction": d, "amount": a, "prev_rank": r, "new_bid": 5000} for d, a, r in moves]


class Strategy(unittest.TestCase):
    def test_25_rules_loaded(self):
        self.assertEqual(len(strategy.STRATEGIES), 25)

    def test_target_reached(self):
        self.assertEqual(strategy.decide(P, "PC", 2, 2, [], 5000)[:2], ("TARGET_REACHED", 0))

    def test_missing_first(self):
        label, amt, _ = strategy.decide(P, "PC", None, 2, [], 5000)
        self.assertEqual((label, amt), ("MISSING_FIRST", 3000))

    def test_overshoot_halves(self):
        label, amt, _ = strategy.decide(P, "PC", 1, 3, hist(("up", 1000, 4)), 5000)
        self.assertEqual(label, "OVERSHOOT_UP_SENSITIVE")   # 4위→1위, 3칸 튐
        label, amt, _ = strategy.decide(P, "PC", 2, 3, hist(("up", 1000, 3)), 5000)
        self.assertEqual((label, amt), ("OVERSHOOT_UP", 500))

    def test_oscillation_converges(self):
        label, amt, _ = strategy.decide(P, "PC", 5, 3, hist(("down", 500, 5), ("up", 500, 4), ("down", 500, 3), ("up", 500, 5)), 5000)
        self.assertEqual((label, amt), ("OSCILLATION_3PLUS", 100))

    def test_near_ceiling(self):
        label, amt, _ = strategy.decide(P, "PC", 6, 3, hist(("up", 2000, 6)), 9500)
        self.assertEqual((label, amt), ("NEAR_CEILING", 100))

    def test_stagnation_steps_up(self):
        label, amt, _ = strategy.decide(P, "PC", 6, 3, hist(("up", 500, 6), ("up", 500, 7)), 5000)
        self.assertEqual(label, "STAGNATION_2")
        self.assertGreater(amt, 500)


class Safety(unittest.TestCase):
    def setUp(self):
        self.work = pathlib.Path(tempfile.mkdtemp())
        self.m = SimulatedMarket({"X": {"PC": 9900, "MO": 1100}}, competitors=0, slots=8)
        self.bot = Orchestrator([P], self.m, self.m, History(), self.work, dry_run=False)

    def test_clamp_and_cooldown(self):
        self.m.rivals = {"PC": [20000] * 7, "MO": [500] * 7}   # PC는 상한까지 올려도 못 따라감, MO는 1위
        t = dt.datetime(2026, 1, 15, 10)
        acts = {a.channel: a for a in self.bot.run_cycle(t)}
        self.assertLessEqual(acts["PC"].new_bid, 10000)
        self.assertGreaterEqual(acts["MO"].new_bid, 1000)
        acts2 = {a.channel: a for a in self.bot.run_cycle(t + dt.timedelta(minutes=2))}
        self.assertEqual(acts2["PC"].label, "COOLDOWN")

    def test_dry_run_changes_nothing(self):
        bot = Orchestrator([P], self.m, self.m, History(), self.work, dry_run=True)
        self.m.rivals = {"PC": [20000] * 7, "MO": [20000] * 7}
        bot.run_cycle(dt.datetime(2026, 1, 15, 10))
        self.assertEqual(self.m.bids["X"], {"PC": 9900, "MO": 1100})


if __name__ == "__main__":
    unittest.main()
