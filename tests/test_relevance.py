"""Filter checks built from real headlines (Rapaport feed, 9-10 December 2026,
and stories from earlier briefings)."""
import unittest

from src.relevance import relevance_score

TRADE_KEEP = [
    "Richemont Ends Its Efforts to Buy De Beers Share",
    "Fair Sentiment at the Hong Kong Shows",
    "EU Blames Russia for Kimberley Process Deadlock",
    "KP Names Armenia Vice Chair, Fails Again to Agree on Communiqué",
    "Birks Revenue Climbs After European Boutique Acquisition",
    "Kering Bets on Jewelry to Offset Gucci Slump",
    "Polished Prices Slip as Holiday Orders Slow",
    "India's Polished Exports Fall 20% in November",
]
TRADE_DROP = [
    "Alrosa Reveals Russia’s First Polished Fancy-Blue Diamond",
    "Trade Secrets: Suppliers, Put Your Retailers Under the Loupe",
    "Jewelry Dealer Lee Siegelson’s Taste for the Exceptional",
    "JAR Diamond Ring from Philanthropist’s Collection Fetches $5M at Sotheby’s",
    "Alrosa to Display $1.4M Diamond at Upcoming Shows",
    "Mumbai-Based Studio Renn Takes Experimental Design to the Next Level",
    "Retailer Once Upon a Diamond Makes Clients’ Dreams Come True",
    "Lucara Names Two Additions to Executive Team",
    "Rapaport Magazine Plumbs Estate Jewelry’s Ever-Growing Appeal",
    "How a Retail Jeweler Sources Natual Diamonds on Rapaport Trade thumbnail",
    "Joshua Freedman",
    "Rapaport’s Heard on the Street Continues the Conversation on Industry Scams",
    "Christie’s New York Sale Rakes In $43.5M",
    "How Andrew Grima’s Daring Designs Defined an Era",
    "December 2026 Archives",
    "Why the Antique and Vintage Market Keeps Getting Better with Time",
    "Elle Fanning Gets Engaged with Asscher-Cut Diamond",
    "The Opportunity in Estate Jewelry",
    "ICA Chief Brandee Dallow Brings Her Diamond Knowledge to the Gem World",
    "Consumers Are Creating a New Generation of Heirlooms",
    "The Power of the Pawn Shop",
    "Digital-First Platform JWL Market Is Merging Past and Future",
    "The Secret to Selling Gem-Set Jewelry",
    "Permission to Plunge into Pre-Owned Jewels",
    "Author Ruth Peltason Offers Keys to the Jewelry Wardrobe",
    "F.P. Journe Watch Rakes In $8.8M at Phillips",
    "The Inside Story on a New Paraiba Supply – in Ethiopia",
]
GENERAL_KEEP = [
    "Signet profits more than double despite weaker bridal demand",
    "Namibia expects sharp fall in diamond revenue",
    "Kimberley Process plenary opens in New Delhi to address global rough-diamond trade",
    "Chinese HPHT rough diamond price increase raises concerns in Surat",
    "UBS: lab-grown diamonds may help Signet margins despite price pressure",
    "De Beers cuts rough prices at December sight",
    "US tariff on Indian diamond imports hits Surat exporters",
]
GENERAL_DROP = [
    "Diamond Dealer sparkles to win the Dubai Creek Mile at Meydan",
    "Treat your wife: top jewelry deals this Black Friday",
    "Diamond earrings on sale for the holidays",
    "Best diamond gift ideas under $500",
    "Diamond heist suspects arrested in Antwerp",
    "Diamonds shine brighter than gold for investors this year",
    "Jeff Koons Balloon Dog sells for record price",
    "New quantum diamond sensor developed in Israel",
    "Celebrity wears 190 carats at gala",
    "Gold and silver rate today (December 10, 2026): Check 24k, 22k, 20k and 18k gold jewellery prices from IBJA, Malabar Gold & Diamonds, Joyalukkas, Kalyan Jewellers and Tanishq",
    "Illegal diamond mining movie set to premiere - Newsday",
    "Still Time for Custom: Overnight Mountings Offers Seven Business Day Fine Jewelry Production",
]


class RelevanceTests(unittest.TestCase):
    def test_trade_publisher_keeps(self):
        for title in TRADE_KEEP:
            self.assertGreater(relevance_score(title, trade_publisher=True), 0, title)

    def test_trade_publisher_drops(self):
        for title in TRADE_DROP:
            self.assertEqual(relevance_score(title, trade_publisher=True), 0, title)

    def test_general_keeps(self):
        for title in GENERAL_KEEP:
            self.assertGreater(relevance_score(title), 0, title)

    def test_general_drops(self):
        for title in GENERAL_DROP:
            self.assertEqual(relevance_score(title), 0, title)
            self.assertEqual(relevance_score(title, trade_publisher=True), 0, title)


if __name__ == "__main__":
    unittest.main()
