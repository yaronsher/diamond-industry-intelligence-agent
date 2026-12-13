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
            self.assertTrue((data / status["israel_date"] / "briefing.md").exists())
            self.assertFalse((data / "2000-01-01").exists())


if __name__ == "__main__":
    unittest.main()
