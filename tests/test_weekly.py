import importlib.util
from datetime import date
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "weekly", Path(__file__).resolve().parents[1] / "site/weekly.py")
weekly = importlib.util.module_from_spec(spec)
spec.loader.exec_module(weekly)

def row(ticker, ex, regular=True):
    return dict(ticker=ticker, ex=ex, regular=regular)

def declaration(record, amount, currency):
    return dict(record=record, amount=amount, currency=currency)

def digest(today, upcoming=(), changes=(), companies=()):
    return weekly.weekly_digest(date.fromisoformat(today), upcoming, changes, companies,
                                lambda a, cur: f"{cur} {a:g}", str)

class WeeklyTest(unittest.TestCase):
    def test_saturday_looks_at_next_week_and_shows_at_most_three_regular_names(self):
        d = digest("2026-12-05", [row("OLD", "2026-12-05"),
            row("SPECIAL", "2026-12-08", False), row("BEP", "2026-12-08"),
            row("BEP", "2026-12-09"), row("CN", "2026-12-09"),
            row("H", "2026-12-11"), row("NEXT", "2026-12-15")])
        self.assertEqual((d["start"], d["end"]), ("2026-12-07", "2026-12-13"))
        self.assertEqual([x["ticker"] for x in d["upcoming"]], ["BEP", "CN", "H"])

    def test_weekdays_never_show_already_passed_dates_as_upcoming(self):
        d = digest("2026-12-10", [row("EARLY", "2026-12-09"),
            row("TODAY", "2026-12-10"), row("NEXT", "2026-12-15")])
        self.assertEqual([x["ticker"] for x in d["upcoming"]], ["TODAY"])

    def test_spotlight_preserves_currency_and_has_zero_based_proportional_bars(self):
        regs = [declaration("2026-12-08", 0.4, "USD"),
                declaration("2026-09-08", 0.3, "USD"),
                declaration("2026-06-08", 0.5, "CAD")]
        d = digest("2026-12-05", [row("BEP", "2026-12-08")], companies=[
            dict(ticker="BEP", fq="Quarterly", regs=regs)])
        self.assertEqual([p["bar"] for p in d["spotlight"]["points"]], [75, 100])
        self.assertEqual([p["amount"] for p in d["spotlight"]["points"]],
                         ["USD 0.3", "USD 0.4"])

    def test_recent_change_uses_the_iso_strings_emitted_by_the_build(self):
        new = dict(filed="2026-12-03", name="TD")
        d = digest("2026-12-05", changes=[
            dict(filed="2026-12-06", name="Future entry"), new,
            dict(filed="2026-11-20", name="Older")])
        self.assertEqual(d["change"], new)

    def test_empty_week_and_expired_change_remain_empty(self):
        d = digest("2026-12-05", changes=[dict(filed="2026-10-01")])
        self.assertEqual(d["upcoming"], [])
        self.assertIsNone(d["change"])
        self.assertIsNone(d["spotlight"])

if __name__ == "__main__":
    unittest.main()
