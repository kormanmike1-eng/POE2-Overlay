"""Regression checks for conservative official exchange screening."""
import unittest

from currency_engine import DIV, EX, screen, scout_names, reference_rates

ITEM = "Metadata/Items/Test/SomeItem"


def market(a, b, low, high, v1=1000, v2=100000, s1=1000, s2=100000, league="League"):
    return {
        "league": league,
        "market_pair": [a, b],
        "volume_traded": {a: v1, b: v2},
        "lowest_stock": {a: s1, b: s2},
        "lowest_ratio": {a: low[0], b: low[1]},
        "highest_ratio": {a: high[0], b: high[1]},
    }


def markets():
    return [
        market(ITEM, DIV, (1, 1), (1, 1), v1=1000, v2=1000, s1=1000, s2=1000),
        market(ITEM, EX, (1, 270), (1, 300), v1=1000, v2=285000, s1=1000, s2=285000),
        market(EX, DIV, (200, 1), (180, 1), v1=250000, v2=1300, s1=250000, s2=1200),
    ]


class ConservativeCurrencyTests(unittest.TestCase):
    def test_worst_case_fully_circular_profit(self):
        rows = screen(markets(), "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80)
        self.assertTrue(rows)
        self.assertGreater(rows[0]["profit"], 0)
        self.assertEqual(rows[0]["route"], (DIV, ITEM, EX, DIV))

    def test_no_spread_rejected(self):
        sample = markets()
        sample[1]["lowest_ratio"][EX] = 190
        sample[1]["highest_ratio"][EX] = 200
        self.assertEqual(screen(sample, "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80), [])

    def test_budget_is_cap_not_exact_size(self):
        result = screen(markets(), "League", {ITEM: "Test Item"}, starts=(DIV,), budget=5000)
        self.assertTrue(result)
        self.assertLess(result[0]["budget"], 5000)
        self.assertGreater(result[0]["profit"], 0)

    def test_missing_stock_rejected(self):
        sample = markets()
        sample[1]["lowest_stock"][EX] = 0
        self.assertEqual(screen(sample, "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80), [])

    def test_low_volume_rejected(self):
        sample = markets()
        sample[0]["volume_traded"][ITEM] = 1
        self.assertEqual(screen(sample, "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80), [])

    def test_market_order_does_not_change_rate(self):
        sample = markets()
        sample[0]["market_pair"].reverse()
        sample[2]["market_pair"].reverse()
        self.assertTrue(screen(sample, "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80))

    def test_missing_item_name_rejected(self):
        self.assertEqual(screen(markets(), "League", {}, starts=(DIV,), budget=80), [])

    def test_duplicate_pair_rejected(self):
        sample = markets()
        sample.append(sample[1])
        self.assertEqual(screen(sample, "League", {ITEM: "Test Item"}, starts=(DIV,), budget=80), [])

    def test_genuine_hourly_base_reference(self):
        rates = reference_rates(markets(), "League")
        divine_to_ex = next(r for r in rates if r["have"] == DIV and r["want"] == EX)
        self.assertGreater(divine_to_ex["average"], 180)
        self.assertEqual(divine_to_ex["low"], 180)
        self.assertEqual(divine_to_ex["high"], 200)

    def test_wrong_league_rejected(self):
        self.assertEqual(screen(markets(), "Different", {ITEM: "Test Item"}, starts=(DIV,), budget=80), [])

    def test_metadata_names(self):
        names = scout_names([{"CurrencyOne": {"BaseItemTypeId": ITEM, "Text": "Test Item"}}])
        self.assertEqual(names[ITEM], "Test Item")


if __name__ == "__main__":
    unittest.main()
