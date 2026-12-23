# Diamond Industry Intelligence

A free, personal daily diamond-trade news briefing.

**How it works**

1. **Evening before, Saturday–Wednesday (about 20:17–23:17 Israel time, with early-morning catch-up runs):** like a newspaper, GitHub Actions gathers the day's news for the next morning's edition by running `src/collect.py`. It reads public news-search RSS feeds (Google News, with Bing News as a backup), keeps headlines that pass the filter in `src/relevance.py`, and saves plain-text files to `data/latest/` and `data/YYYY-MM-DD/` (kept 14 days).
2. **Morning, Sunday–Thursday (from about 09:07 Israel time):** a Claude scheduled task reads `data/latest/` (checking `briefing_date` is today), checks each story, writes the email in the agreed format and sends it to the owner by email. Nothing private is ever stored here.

**Files the email task reads**

- `articles.json`: kept stories (headline, publisher, link, time, markets)
- `collection_status.json`: `sources_responded`, `partial_coverage` or `source_outage`, plus the Israel date
- `source_status.json`: per-feed counts, errors and the headlines the filter rejected (handy for tuning)
- `briefing.md`: a plain headline list

**Rules**

- Free only: no paid APIs, standard-library Python, about 20 seconds of runner time a day.
- Headlines and links only. Nothing private is stored here.
- Run the checks with `python3 -m unittest discover -s tests`.
