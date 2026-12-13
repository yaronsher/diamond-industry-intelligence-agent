"""Headline relevance filter for diamond-trade news.

Works on headlines only. It decides which candidates are worth passing to the
daily email step; the email step still verifies each story before using it.

Two rules:
- Trade publishers (Rapaport, JCK, National Jeweler, IDEX, Jewellery Outlook)
  write for the trade, so their headlines often leave out the word "diamond".
  For them we need a business or policy signal, and no feature/lifestyle signal.
- Every other source must mention diamonds (or a known trade company) AND carry
  a strong trade signal. A diamond mention plus "sale", "deal" or "price" alone
  is not enough.
"""
from __future__ import annotations

import re

# Clear non-trade content: lifestyle, features, celebrity, auctions, other gems,
# horse racing, crime, art and generic finance metaphors.
EXCLUDE = (
    # magazine features and lifestyle
    "trade secrets", "heard on the street", "archives", "thumbnail", "magazine",
    "studio", "design", "designs", "designer", "collection", "author", "wardrobe",
    "heirloom", "estate jewel", "vintage", "antique", "pawn", "pre-owned",
    "taste for", "dreams come true", "secret to", "opportunity in", "keys to",
    "gift guide", "gift ideas", "best gifts", "shop now", "deals on", "jewelry deals",
    "jewellery deals", "black friday", "cyber monday", "lookbook", "fashion",
    "red carpet", "celebrity", "engaged", "engagement ring", "wedding", "gala",
    "wears", "royal", "jewel of the week", "editor's pick", "editor’s pick",
    "guest post", "podcast", "webinar", "interview", "profile",
    # auctions, display pieces, watches, other gems
    "auction", "sotheby", "christie", "phillips", "bonhams", "fetches", "rakes in",
    "on display", "to display", "unveil", "showcase", "exhibit", "museum", "watch",
    "paraiba", "emerald", "ruby", "rubies", "sapphire", "pearl", "tourmaline",
    "spinel", "opal", "tanzanite",
    # people moves
    "names two", "appoints", "appointed", "hires", "joins as", "executive team",
    # unrelated uses of "diamond"
    "horse", "racing", "jockey", "derby", "racecourse", "meydan", "diamond league",
    "diamond dealer sparkles", "diamond jubilee", "diamond anniversary",
    "diamond heist", "robbery", "stolen", "murder", "arrested", "execution",
    "black diamond", "diamondbacks", "diamond hands", "diamond princess",
    "diamond platnumz", "neil diamond", "diamond semiconductor", "quantum diamond",
    "diamond material", "industrial diamond", "balloon dog", "jeff koons",
    "diamonds shine brighter", "gold and silver prices",
    # daily gold-rate notices, films and advertorials
    "gold rate", "silver rate", "gold price today", "movie", "film", "premiere",
    "still time for",
)
EXCLUDE_START = ("how ", "why ", "what ", "the secret", "the power of", "the opportunity")

POLICY = (
    "kimberley process", "kp ", "tariff", "sanction", "customs duty", "import duty",
    "export duty", "ban on", "bans ", "regulation", "regulator", "ftc", "g7",
    "traceability", "certification scheme", "imprest", "export curb", "import curb",
)
# Strong trade signals: enough on their own for trade publishers, and enough
# with a diamond mention for other sources.
STRONG = (
    "export", "import", "revenue", "profit", "earnings", "results", "quarter",
    "forecast", "outlook", "guidance", "production", "output", "demand", "supply",
    "mining", "miner", "mines", "producer", "tender", "inventory", "stockpile",
    "lab-grown", "lab grown", "synthetic", "sentiment", "acquisition", "acquire",
    "merger", "stake", "takeover", "buy de beers", "to buy", "sells ", "sale of",
    "bankrupt", "insolvency", "closes", "closure", "layoff", "job cuts",
    "record", "slump", "slowdown", "recovery", "rapi", "price list",
    "prices", "pricing", "discount", "trading", "bourse", "liquidity",
)
MOVEMENT = (
    "rise", "rises", "rising", "rose", "fall", "falls", "fell", "drop", "drops",
    "decline", "declines", "climb", "climbs", "slip", "slips", "slow", "slows",
    "soften", "softens", "firm", "firms", "steady", "stable", "weak", "weaker",
    "strong", "stronger", "jump", "jumps", "surge", "surges", "plunge", "plunges",
    "gain", "gains", "loss", "losses", "offset", "cut", "cuts", "deadlock",
)
DIAMOND_PHRASES = (
    "diamond price", "diamond prices", "diamond market", "diamond industry",
    "diamond trade", "diamond trader", "diamond sector", "diamond export",
    "diamond import", "diamond demand", "diamond supply", "diamond sales",
    "diamond miner", "diamond mining", "diamond mine", "diamond producer",
    "diamond production", "diamond tender", "diamond jewelry sales",
    "diamond jewellery sales", "rough diamond", "polished diamond",
    "lab-grown diamond", "lab grown diamond", "natural diamond",
    "diamond manufacturing", "diamond cutting", "diamond polishing",
    "diamond bourse", "diamond exchange",
)
COMPANIES = (
    "de beers", "alrosa", "debswana", "lucara", "petra diamonds", "okavango diamond",
    "catoca", "endiama", "rio tinto", "signet", "kay jewelers", "zales",
    "brilliant earth", "pandora", "tiffany", "richemont", "kering", "lvmh",
    "chow tai fook", "titan", "tanishq", "kalyan", "malabar gold", "birks",
    "blue nile", "sarine", "gia ", "igi ", "rapaport", "rapnet", "gjepc", "awdc",
    "dmcc", "bharat diamond bourse", "israel diamond exchange",
    "world diamond council", "natural diamond council",
)


def _has(text: str, terms) -> bool:
    return any(term in text for term in terms)


def _has_word(text: str, words) -> bool:
    return any(re.search(r"\b" + re.escape(w) + r"\b", text) for w in words)


def normalize(title: str) -> str:
    t = title.casefold().replace("’", "'").replace("–", "-").replace("—", "-")
    return " " + re.sub(r"\s+", " ", t).strip() + " "


def relevance_score(title: str, trade_publisher: bool = False) -> int:
    """Return 0 to drop the headline, otherwise a priority score (higher first)."""
    t = normalize(title)
    if _has(t, EXCLUDE) or t.strip().startswith(EXCLUDE_START):
        return 0
    policy = _has(t, POLICY)
    strong = _has(t, STRONG)
    movement = _has_word(t, MOVEMENT)
    company = _has(t, COMPANIES)
    diamond = "diamond" in t
    if trade_publisher:
        keep = policy or strong or movement
    else:
        keep = (diamond or company) and (
            _has(t, DIAMOND_PHRASES) or policy or strong
            or (company and movement)
        )
    if not keep:
        return 0
    score = 50
    score += 20 if policy else 0
    score += 15 if _has(t, ("price", "pricing", "rough", "polished", "rapi", "tender")) else 0
    score += 10 if strong else 0
    score += 10 if company else 0
    score += 5 if diamond else 0
    return min(score, 100)


def story_key(title: str) -> str:
    """Exact-headline dedupe key (case and punctuation ignored)."""
    return re.sub(r"[^a-z0-9]+", "", title.casefold())
