"""Daily diamond-trade news collector (free, standard library only).

Reads public news-search RSS feeds (Google News, with Bing News as a fallback),
keeps headlines that pass the relevance filter, and writes plain-text JSON files
that the 07:00 email task reads straight from the repository:

  data/latest/articles.json           kept stories (headline, publisher, link, time)
  data/latest/source_status.json      per-feed counts, errors and rejected headlines
  data/latest/collection_status.json  overall state, Israel date, run time
  data/latest/briefing.md             simple headline list for humans
  data/YYYY-MM-DD/...                 the same files, kept for 14 days

Nothing private is collected or stored here. Headlines and links only.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .relevance import relevance_score, story_key

ROOT = Path(__file__).resolve().parents[1]
ISRAEL = ZoneInfo("Asia/Jerusalem")
USER_AGENT = "Mozilla/5.0 (personal diamond-news briefing; RSS reader)"
KEEP_DAYS = 14
MARKETS = {
    "USA": ("united states", "u.s.", " us ", "america", "new york", "las vegas"),
    "Belgium": ("belgium", "antwerp", "belgian", "awdc"),
    "India": ("india", "indian", "surat", "mumbai", "gjepc"),
    "Dubai/UAE": ("dubai", "uae", "emirates", "dmcc"),
    "Israel": ("israel", "ramat gan", "tel aviv"),
}


def fetch(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def google_url(query: str) -> str:
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})


def bing_url(query: str) -> str:
    q = " ".join(w for w in query.split() if not w.startswith("when:"))
    # Newest first: Bing's default order is relevance, which returns years-old items.
    return "https://www.bing.com/news/search?" + urllib.parse.urlencode(
        {"q": q, "format": "rss", "qft": 'sortbydate="1"', "setlang": "en"})


def bing_target(link: str) -> str:
    """Bing wraps each story in a click-tracking link; return the publisher's URL."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
    target = (query.get("url") or [""])[0]
    return target if target.startswith(("https://", "http://")) else link


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def domain_ok(url: str, domains: list[str]) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in domains)


def parse_feed(content: bytes, provider: str) -> list[dict]:
    root = ET.fromstring(content)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        src = item.find("source")
        publisher = (src.text or "").strip() if src is not None else ""
        publisher_url = src.get("url", "") if src is not None else ""
        if provider == "bing":
            link = bing_target(link)
            publisher_url = link
            for child in item:
                if child.tag.endswith("Source") and (child.text or "").strip():
                    publisher = child.text.strip()
        if provider == "google" and publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3].strip()
        items.append({
            "title": title, "url": link, "publisher": publisher,
            "publisher_url": publisher_url,
            "published": parse_date(item.findtext("pubDate")),
        })
    return items


def read_source(source: dict, skip_google: bool = False) -> tuple[list[dict], str, str]:
    """Google News first (two tries), then Bing News.
    Returns items, provider and the Google error that caused a fallback (if any)."""
    errors = ["Google News: skipped after repeated failures this run"] if skip_google else []
    for attempt in range(0 if skip_google else 2):
        try:
            return parse_feed(fetch(google_url(source["query"])), "google"), "google_news", ""
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
            errors.append(f"Google News: {exc}"[:160])
            if attempt == 0:
                time.sleep(2)
    try:
        return (parse_feed(fetch(bing_url(source["query"])), "bing"), "bing_news",
                "; ".join(errors))
    except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
        errors.append(f"Bing News: {exc}"[:160])
    raise RuntimeError("; ".join(errors))


def collect(sources: list[dict], start: datetime, end: datetime):
    kept: dict[str, dict] = {}
    statuses = []
    google_failures = 0  # consecutive feeds where Google News did not answer
    for source in sources:
        if source.get("enabled", True) is False:
            statuses.append({"source": source["id"], "status": "disabled"})
            continue
        try:
            items, provider, google_error = read_source(source, skip_google=google_failures >= 2)
        except RuntimeError as exc:
            google_failures += 1
            statuses.append({"source": source["id"], "status": "error", "error": str(exc)})
            continue
        google_failures = 0 if provider == "google_news" else google_failures + 1
        trade = bool(source.get("trade_publisher"))
        domains = source.get("domains", [])
        in_window = kept_here = 0
        rejected = []
        for item in items:
            if not item["title"] or not item["url"].startswith(("https://", "http://")):
                continue
            if domains and not domain_ok(item["publisher_url"], domains):
                continue
            if item["published"] is None or not (start <= item["published"] <= end):
                continue
            in_window += 1
            score = relevance_score(item["title"], trade_publisher=trade)
            if score == 0:
                if len(rejected) < 25:
                    rejected.append(item["title"])
                continue
            key = story_key(item["title"])
            if key in kept:
                continue  # earlier (publisher) sources keep their attribution
            kept_here += 1
            text = " " + item["title"].casefold() + " "
            kept[key] = {
                "title": item["title"],
                "source_name": item["publisher"] or source["name"],
                "url": item["url"],
                "link_kind": ("Google News story link (not the publisher's direct URL)"
                              if provider == "google_news" else "Publisher's direct URL (via Bing News)"),
                "published_at": item["published"].isoformat(),
                "found_by": source["id"],
                "markets": [m for m, words in MARKETS.items() if any(w in text for w in words)]
                           or ([source["market"]] if source.get("market") else []),
                "priority_score": score,
            }
        status = {
            "source": source["id"], "status": "ok", "provider": provider,
            "feed_items": len(items), "in_window": in_window, "kept": kept_here,
            "rejected_headlines": rejected,
        }
        if google_error:
            status["google_error"] = google_error
        statuses.append(status)
    articles = sorted(kept.values(), key=lambda a: (-a["priority_score"], a["published_at"]))
    return articles, statuses


def briefing_md(articles, state, israel_date, hours) -> str:
    lines = [f"# Diamond news candidates | {israel_date}", "",
             f"Collection state: {state}. Lookback: {hours} hours. Stories kept: {len(articles)}.",
             "Headlines only. The email step verifies each story before using it.", ""]
    for a in articles:
        lines += [f"- **{a['title']}** ({a['source_name']})", f"  {a['url']}"]
    if not articles:
        lines.append("No stories passed the filter in this window.")
    return "\n".join(lines) + "\n"


def write_outputs(out_dir: Path, articles, statuses, status) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "articles.json").write_text(json.dumps(articles, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "source_status.json").write_text(json.dumps(statuses, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "collection_status.json").write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "briefing.md").write_text(
        briefing_md(articles, status["state"], status["israel_date"], status["lookback_hours"]), encoding="utf-8")


def prune(data_dir: Path, today: datetime) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).date()
    for child in data_dir.iterdir():
        try:
            day = datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if child.is_dir() and day < cutoff:
            shutil.rmtree(child)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=0,
                        help="Lookback in hours; default 72 on Sunday, 24 otherwise")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "sources.json")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    local = now.astimezone(ISRAEL)
    hours = args.hours or (72 if local.weekday() == 6 else 24)
    if not 1 <= hours <= 240:
        parser.error("--hours must be between 1 and 240")
    sources = json.loads(args.config.read_text(encoding="utf-8"))
    articles, statuses = collect(sources, now - timedelta(hours=hours), now)

    ok = sum(s["status"] == "ok" for s in statuses)
    errors = sum(s["status"] == "error" for s in statuses)
    state = "source_outage" if ok == 0 else ("partial_coverage" if errors else "sources_responded")
    status = {
        "state": state,
        "israel_date": local.strftime("%Y-%m-%d"),
        "collected_at_utc": now.isoformat(timespec="seconds"),
        "collected_at_israel": local.isoformat(timespec="seconds"),
        "lookback_hours": hours,
        "articles": len(articles),
        "responsive_sources": ok,
        "failed_sources": errors,
        "note": "No stories does not mean no market activity. A source outage is never a market summary.",
    }
    write_outputs(args.data / "latest", articles, statuses, status)
    write_outputs(args.data / status["israel_date"], articles, statuses, status)
    prune(args.data, now)
    print(f"{state}: {len(articles)} stories kept from {ok} feeds ({errors} failed), "
          f"lookback {hours}h, Israel date {status['israel_date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""Daily diamond-trade news collector (free, standard library only).

Reads public news-search RSS feeds (Google News, with Bing News as a fallback),
keeps headlines that pass the relevance filter, and writes plain-text JSON files
that the 07:00 email task reads straight from the repository:

  data/latest/articles.json           kept stories (headline, publisher, link, time)
  data/latest/source_status.json      per-feed counts, errors and rejected headlines
  data/latest/collection_status.json  overall state, Israel date, run time
  data/latest/briefing.md             simple headline list for humans
  data/YYYY-MM-DD/...                 the same files, kept for 14 days

Nothing private is collected or stored here. Headlines and links only.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .relevance import relevance_score, story_key

ROOT = Path(__file__).resolve().parents[1]
ISRAEL = ZoneInfo("Asia/Jerusalem")
USER_AGENT = "Mozilla/5.0 (personal diamond-news briefing; RSS reader)"
KEEP_DAYS = 14
MARKETS = {
    "USA": ("united states", "u.s.", " us ", "america", "new york", "las vegas"),
    "Belgium": ("belgium", "antwerp", "belgian", "awdc"),
    "India": ("india", "indian", "surat", "mumbai", "gjepc"),
    "Dubai/UAE": ("dubai", "uae", "emirates", "dmcc"),
    "Israel": ("israel", "ramat gan", "tel aviv"),
}


def fetch(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def google_url(query: str) -> str:
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})


def bing_url(query: str) -> str:
    q = " ".join(w for w in query.split() if not w.startswith("when:"))
    # Newest first: Bing's default order is relevance, which returns years-old items.
    return "https://www.bing.com/news/search?" + urllib.parse.urlencode(
        {"q": q, "format": "rss", "qft": 'sortbydate="1"', "setlang": "en"})


def bing_target(link: str) -> str:
    """Bing wraps each story in a click-tracking link; return the publisher's URL."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
    target = (query.get("url") or [""])[0]
    return target if target.startswith(("https://", "http://")) else link


def parse_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def domain_ok(url: str, domains: list[str]) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold().removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in domains)


def parse_feed(content: bytes, provider: str) -> list[dict]:
    root = ET.fromstring(content)
    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        src = item.find("source")
        publisher = (src.text or "").strip() if src is not None else ""
        publisher_url = src.get("url", "") if src is not None else ""
        if provider == "bing":
            link = bing_target(link)
            publisher_url = link
            for child in item:
                if child.tag.endswith("Source") and (child.text or "").strip():
                    publisher = child.text.strip()
        if provider == "google" and publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3].strip()
        items.append({
            "title": title, "url": link, "publisher": publisher,
            "publisher_url": publisher_url,
            "published": parse_date(item.findtext("pubDate")),
        })
    return items


def read_source(source: dict) -> tuple[list[dict], str, str]:
    """Google News first (two tries), then Bing News.
    Returns items, provider and the Google error that caused a fallback (if any)."""
    errors = []
    for attempt in range(2):
        try:
            return parse_feed(fetch(google_url(source["query"])), "google"), "google_news", ""
        except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
            errors.append(f"Google News: {exc}"[:160])
            if attempt == 0:
                time.sleep(2)
    try:
        return (parse_feed(fetch(bing_url(source["query"])), "bing"), "bing_news",
                "; ".join(errors))
    except (urllib.error.URLError, TimeoutError, ET.ParseError, OSError) as exc:
        errors.append(f"Bing News: {exc}"[:160])
    raise RuntimeError("; ".join(errors))


def collect(sources: list[dict], start: datetime, end: datetime):
    kept: dict[str, dict] = {}
    statuses = []
    for source in sources:
        if source.get("enabled", True) is False:
            statuses.append({"source": source["id"], "status": "disabled"})
            continue
        try:
            items, provider, google_error = read_source(source)
        except RuntimeError as exc:
            statuses.append({"source": source["id"], "status": "error", "error": str(exc)})
            continue
        trade = bool(source.get("trade_publisher"))
        domains = source.get("domains", [])
        in_window = kept_here = 0
        rejected = []
        for item in items:
            if not item["title"] or not item["url"].startswith(("https://", "http://")):
                continue
            if domains and not domain_ok(item["publisher_url"], domains):
                continue
            if item["published"] is None or not (start <= item["published"] <= end):
                continue
            in_window += 1
            score = relevance_score(item["title"], trade_publisher=trade)
            if score == 0:
                if len(rejected) < 25:
                    rejected.append(item["title"])
                continue
            key = story_key(item["title"])
            if key in kept:
                continue  # earlier (publisher) sources keep their attribution
            kept_here += 1
            text = " " + item["title"].casefold() + " "
            kept[key] = {
                "title": item["title"],
                "source_name": item["publisher"] or source["name"],
                "url": item["url"],
                "link_kind": ("Google News story link (not the publisher's direct URL)"
                              if provider == "google_news" else "Publisher's direct URL (via Bing News)"),
                "published_at": item["published"].isoformat(),
                "found_by": source["id"],
                "markets": [m for m, words in MARKETS.items() if any(w in text for w in words)]
                           or ([source["market"]] if source.get("market") else []),
                "priority_score": score,
            }
        status = {
            "source": source["id"], "status": "ok", "provider": provider,
            "feed_items": len(items), "in_window": in_window, "kept": kept_here,
            "rejected_headlines": rejected,
        }
        if google_error:
            status["google_error"] = google_error
        statuses.append(status)
    articles = sorted(kept.values(), key=lambda a: (-a["priority_score"], a["published_at"]))
    return articles, statuses


def briefing_md(articles, state, israel_date, hours) -> str:
    lines = [f"# Diamond news candidates | {israel_date}", "",
             f"Collection state: {state}. Lookback: {hours} hours. Stories kept: {len(articles)}.",
             "Headlines only. The email step verifies each story before using it.", ""]
    for a in articles:
        lines += [f"- **{a['title']}** ({a['source_name']})", f"  {a['url']}"]
    if not articles:
        lines.append("No stories passed the filter in this window.")
    return "\n".join(lines) + "\n"


def write_outputs(out_dir: Path, articles, statuses, status) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "articles.json").write_text(json.dumps(articles, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "source_status.json").write_text(json.dumps(statuses, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "collection_status.json").write_text(json.dumps(status, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "briefing.md").write_text(
        briefing_md(articles, status["state"], status["israel_date"], status["lookback_hours"]), encoding="utf-8")


def prune(data_dir: Path, today: datetime) -> None:
    cutoff = (today - timedelta(days=KEEP_DAYS)).date()
    for child in data_dir.iterdir():
        try:
            day = datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if child.is_dir() and day < cutoff:
            shutil.rmtree(child)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=int, default=0,
                        help="Lookback in hours; default 72 on Sunday, 24 otherwise")
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "sources.json")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args(argv)

    now = datetime.now(timezone.utc)
    local = now.astimezone(ISRAEL)
    hours = args.hours or (72 if local.weekday() == 6 else 24)
    if not 1 <= hours <= 240:
        parser.error("--hours must be between 1 and 240")
    sources = json.loads(args.config.read_text(encoding="utf-8"))
    articles, statuses = collect(sources, now - timedelta(hours=hours), now)

    ok = sum(s["status"] == "ok" for s in statuses)
    errors = sum(s["status"] == "error" for s in statuses)
    state = "source_outage" if ok == 0 else ("partial_coverage" if errors else "sources_responded")
    status = {
        "state": state,
        "israel_date": local.strftime("%Y-%m-%d"),
        "collected_at_utc": now.isoformat(timespec="seconds"),
        "collected_at_israel": local.isoformat(timespec="seconds"),
        "lookback_hours": hours,
        "articles": len(articles),
        "responsive_sources": ok,
        "failed_sources": errors,
        "note": "No stories does not mean no market activity. A source outage is never a market summary.",
    }
    write_outputs(args.data / "latest", articles, statuses, status)
    write_outputs(args.data / status["israel_date"], articles, statuses, status)
    prune(args.data, now)
    print(f"{state}: {len(articles)} stories kept from {ok} feeds ({errors} failed), "
          f"lookback {hours}h, Israel date {status['israel_date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
