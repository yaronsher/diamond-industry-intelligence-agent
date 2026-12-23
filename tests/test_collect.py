"""End-to-end collector check with a sample Google News feed (no network)."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest import mock

from src import collect


def sample_feed(now):
    recent = format_datetime(now - timedelta(hours=3))
    old = format_datetime(now - timedelta(days=5))
    def item(title, when, url="https://rapaport.com"):
        return (f"<item><title>{title} - Rapaport</title>"
                f"<link>https://news.google.com/rss/articles/{abs(hash(title))}?oc=5</link>"
                f"<pubDate>{when}</pubDate><source url=\"{url}\">Rapaport</source></item>")
    return ("<?xml version='1.0'?><rss version='2.0'><channel>"
            + item("Fair Sentiment at the Hong Kong Shows", recent)
            + item("Elle Fanning Gets Engaged with Asscher-Cut Diamond", recent)
            + item("EU Blames Russia for Kimberley Process Deadlock", old)
            + item("Polished Prices Slip as Holiday Orders Slow", recent, "https://example.com")
            + "</channel></rss>").encode()


class CollectorTests(unittest.TestCase):
    def test_end_to_end(self):
        now = datetime.now(timezone.utc)
        sources = [{"id": "rapaport", "name": "Rapaport", "query": "site:rapaport.com",
                    "trade_publisher": True, "domains": ["rapaport.com"]},
                   {"id": "broken", "name": "Broken", "query": "x"}]

        def fake_fetch(url, timeout=15):
            if "q=x" in url:
                raise collect.urllib.error.URLError("HTTP 503")
            return sample_feed(now)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(collect, "fetch", fake_fetch), \
                mock.patch.object(collect.time, "sleep", lambda s: None):
            cfg = Path(tmp) / "sources.json"
            cfg.write_text(json.dumps(sources))
            data = Path(tmp) / "data"
            (data / "2000-01-01").mkdir(parents=True)  # old folder gets pruned
            collect.main(["--hours", "24", "--config", str(cfg), "--data", str(data)])

            articles = json.loads((data / "latest" / "articles.json").read_text())
            status = json.loads((data / "latest" / "collection_status.json").read_text())
            sources_out = json.loads((data / "latest" / "source_status.json").read_text())

            self.assertEqual([a["title"] for a in articles], ["Fair Sentiment at the Hong Kong Shows"])
            self.assertEqual(articles[0]["source_name"], "Rapaport")
            self.assertTrue(articles[0]["url"].startswith("https://news.google.com/"))
            self.assertEqual(status["state"], "partial_coverage")
            self.assertEqual(sources_out[0]["rejected_headlines"],
                             ["Elle Fanning Gets Engaged with Asscher-Cut Diamond"])
            self.assertIn("Bing News", sources_out[1]["error"])
            self.assertTrue((data / status["briefing_date"] / "briefing.md").exists())
            self.assertFalse((data / "2000-01-01").exists())


def bing_feed(now):
    recent = format_datetime(now - timedelta(hours=2))
    old = format_datetime(now - timedelta(days=4000))
    def item(title, when, target):
        link = ("http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;aid=&amp;url="
                + target.replace(":", "%3a").replace("/", "%2f") + "&amp;mkt=en-ww")
        return (f"<item><title>{title}</title><link>{link}</link>"
                f"<pubDate>{when}</pubDate><News:Source>Rapaport</News:Source></item>")
    return ("<?xml version='1.0'?><rss xmlns:News='https://www.bing.com/news' version='2.0'><channel>"
            + item("Fair Sentiment at the Hong Kong Shows", recent, "https://rapaport.com/news/fair-sentiment/")
            + item("Antwerp Banks Agree on Diamonds as Collateral", old, "https://www.reuters.com/x/")
            + "</channel></rss>").encode()


class BingFallbackTests(unittest.TestCase):
    def test_google_down_bing_used(self):
        now = datetime.now(timezone.utc)
        sources = [{"id": "rapaport", "name": "Rapaport", "query": "site:rapaport.com when:3d",
                    "trade_publisher": True, "domains": ["rapaport.com"]}]
        seen = []

        def fake_fetch(url, timeout=15):
            seen.append(url)
            if "news.google.com" in url:
                raise collect.urllib.error.URLError("HTTP 503")
            return bing_feed(now)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(collect, "fetch", fake_fetch), \
                mock.patch.object(collect.time, "sleep", lambda s: None):
            cfg = Path(tmp) / "sources.json"
            cfg.write_text(json.dumps(sources))
            data = Path(tmp) / "data"
            collect.main(["--hours", "24", "--config", str(cfg), "--data", str(data)])
            articles = json.loads((data / "latest" / "articles.json").read_text())
            status = json.loads((data / "latest" / "source_status.json").read_text())[0]

        self.assertIn("sortbydate", seen[-1])
        self.assertNotIn("when%3A", seen[-1])
        self.assertEqual(status["provider"], "bing_news")
        self.assertIn("503", status["google_error"])
        self.assertEqual(status["in_window"], 1)
        self.assertEqual(articles[0]["title"], "Fair Sentiment at the Hong Kong Shows")
        self.assertEqual(articles[0]["url"], "https://rapaport.com/news/fair-sentiment/")
        self.assertEqual(articles[0]["source_name"], "Rapaport")

    def test_google_skipped_after_two_failures(self):
        now = datetime.now(timezone.utc)
        sources = [{"id": f"s{i}", "name": f"S{i}", "query": f"diamond q{i}"} for i in range(5)]
        google_calls = []

        def fake_fetch(url, timeout=15):
            if "news.google.com" in url:
                google_calls.append(url)
                raise collect.urllib.error.URLError("timed out")
            return bing_feed(now)

        with mock.patch.object(collect, "fetch", fake_fetch), \
                mock.patch.object(collect.time, "sleep", lambda s: None):
            collect.collect(sources, now - timedelta(hours=24), now)
        # two tries each for the first two feeds, then Google is not asked again
        self.assertEqual(len(google_calls), 4)


if __name__ == "__main__":
    unittest.main()


class BriefingDateTests(unittest.TestCase):
    def test_evening_is_for_tomorrow_morning(self):
        from datetime import datetime
        evening = datetime(2026, 12, 23, 20, 17, tzinfo=collect.ISRAEL)
        self.assertEqual(collect.briefing_date(evening).isoformat(), "2026-12-24")

    def test_after_midnight_and_morning_are_for_today(self):
        from datetime import datetime
        for hour in (0, 5, 9):
            t = datetime(2026, 12, 24, hour, 17, tzinfo=collect.ISRAEL)
            self.assertEqual(collect.briefing_date(t).isoformat(), "2026-12-24")
