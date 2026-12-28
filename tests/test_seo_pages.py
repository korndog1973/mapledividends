"""Regression tests for answer-first SEO text; no network or data updates."""
from datetime import date
from pathlib import Path
from unittest.mock import patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import build as B
import seo

ROW = dict(slug="cm", ticker="CM", name="Canadian Imperial Bank of Commerce",
           ex_h="Dec 29, 2026", pay_h="Jan 28, 2027", amount_h="C$1.27", freq="Quarterly")

class SeoPageTest(unittest.TestCase):
    def render(self, template, path, **context):
        return B.env.get_template(template).render(
            site_url="https://mapledividends.com", path=path,
            title="MapleDividends evergreen title", description="Decl arations",
            build_id="20261228", build_date_human="Dec 28, 2026",
            year=2026, referrals=[], beacon_token="", **context)

    def test_tsx_title_evergreen_including_cibc_common_name(self):
        self.assertEqual(B.seo_title(ROW["name"], "CM"),
                         "CIBC (CM) dividend: ex-date, amount & history")
        self.assertIn("Enbridge (ENB) dividend:", B.seo_title("Enbridge Inc.", "ENB"))
        self.assertIn("2026:", B.seo_title("Apple Inc.", "AAPL", 2026)) # U.S. title unaffected.

    def test_meta_never_says_dividend_paid_after_the_record_date(self):
        with patch.object(B, "TODAY", date(2027, 1, 1)):
            text = B.seo_desc(ROW["name"], "CM", ROW, "Quarterly", "TSX", "2026-12-29", "Sources.")
        self.assertIn("Latest ex-dividend date Dec 29, 2026", text)
        self.assertIn("declared pay date Jan 28, 2027", text)
        self.assertNotIn("paid Jan 28", text)

    def test_faq_uses_scheduled_and_declared_payment_not_paid(self):
        c = dict(ticker="CM", name=ROW["name"])
        L = dict(ROW, unit="share", record_h=ROW["ex_h"])
        nxt = dict(record="2026-12-29", pay="2027-01-28", amount_h=ROW["amount_h"])
        upcoming = seo.faq(c, L, nxt, B.dh)[0][1]
        previous = seo.faq(c, L, None, B.dh)[0][1]
        self.assertIn("scheduled payment date of Jan 28, 2027", upcoming)
        self.assertIn("declared payment date Jan 28, 2027", previous)

    def test_calendar_groups_and_cross_links_use_fixture_data(self):
        html = self.render("calendar.html", "/calendar/", today_h="Dec 28, 2026",
                           groups=[dict(date_h=ROW["ex_h"], rows=[ROW])], rgroups=[])
        self.assertIn("Next listed ex-dividend date: Dec 29, 2026", html)
        self.assertIn("1 verified declaration on that date.", html)
        self.assertIn("C$1.27", html)
        self.assertIn('href="/sectors/banks/"', html)
        self.assertIn("What is the difference between the ex-date and the pay date?", html)
        self.assertIn("does not cover every TSX stock", html)

    def test_empty_calendar_has_no_invented_next_date(self):
        html = self.render("calendar.html", "/calendar/", today_h="Dec 28, 2026",
                           groups=[], rgroups=[])
        self.assertIn("No upcoming ex-dates in our verified data yet.", html)
        self.assertNotIn("Next listed ex-dividend date:", html)

    def test_bank_hub_and_company_directory_show_pay_dates(self):
        hub = self.render("hub.html", "/sectors/banks/", crumb="Banks",
                          h1="Canadian bank stocks: dividend dates and payments",
                          intro=seo.SECTORS["banks"]["intro"], rows=[ROW],
                          upcoming=[ROW], base="/dividends/", here="banks",
                          sectors=seo.SECTORS, missing=[])
        directory = self.render("companies.html", "/companies/", rows=[ROW])
        for page in (hub, directory):
            self.assertIn("C$1.27", page)
            self.assertIn("Jan\u00a028, 2027", page)
            self.assertIn('href="/dividends/cm/"', page)
            self.assertIn('href="/calendar/"', page)
        self.assertIn("Next listed ex-date in this sector: Dec 29, 2026", hub)

if __name__ == "__main__":
    unittest.main()
