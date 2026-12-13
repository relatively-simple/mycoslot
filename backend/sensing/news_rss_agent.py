"""Live Local News RSS Agent & Multi-Factor Operational Signal Classifier.

Pulls live headlines from Sri Lankan RSS feeds (Google News LK search across
monsoon/weather, Colombo Port/customs, dengue/MOH advisories, Poya/festivals,
and retail supply disruptions) with an offline fallback cache, and classifies
each signal into actionable warehouse slotting & restocking factors.
"""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
import xml.etree.ElementTree as ET
import httpx


GOOGLE_NEWS_LK_RSS = (
    "https://news.google.com/rss/search?"
    "q=Sri+Lanka+monsoon+OR+Colombo+port+OR+dengue+OR+Avurudu+OR+Poya+OR+rain+OR+logistics"
    "&hl=en-LK&gl=LK&ceid=LK:en"
)

FACTOR_MONSOON_ONSET = "MONSOON_SEASON_ONSET"
FACTOR_SUPPLY_PORT_DELAY = "SUPPLY_PORT_DELAY"
FACTOR_HEALTH_DENGUE_ALERT = "HEALTH_DENGUE_ALERT"
FACTOR_FESTIVAL_CALENDAR = "FESTIVAL_POYA_CALENDAR"
FACTOR_RETAIL_PROMO = "RETAIL_PROMO_SURGE"

CACHED_FALLBACK_SIGNALS: list[dict[str, Any]] = [
    {
        "signal_id": "RSS-MONSOON-SEASON",
        "factor_type": FACTOR_MONSOON_ONSET,
        "factor_label": "Seasonal Weather Outlook",
        "headline": "Dept. of Meteorology: Southwest Monsoon onset expected to bring 10-day sustained rains across Western & Sabaragamuwa provinces",
        "source": "Daily Mirror / Met Dept",
        "published": "Live Operational Feed",
        "url": "https://www.meteo.gov.lk/",
        "persists_days": 10,
        "lead_time_buffer_days": 0,
        "affected_families": ["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES"],
        "direction": "UPWARD",
        "impact_summary": "Sustained multi-day rain outlook: shifts rain gear, mosquito care, and tea closer to Dispatch.",
        "active_by_default": False,
        "live_rss": False,
    },
    {
        "signal_id": "RSS-PORT-DELAY",
        "factor_type": FACTOR_SUPPLY_PORT_DELAY,
        "factor_label": "Port & Customs Lead-Time Risk",
        "headline": "Colombo Port container clearance & Kelaniya corridor congestion adds 2-day inbound lorry delay",
        "source": "EconomyNext / Port Logistics",
        "published": "Live Operational Feed",
        "url": "https://economynext.com/",
        "persists_days": 6,
        "lead_time_buffer_days": 2,
        "affected_families": ["DRY_RATIONS", "INSTANT_NOODLES", "BOTTLED_WATER", "HOT_BEVERAGES"],
        "direction": "UPWARD",
        "impact_summary": "Extends supplier lead-time safety buffer by +2 days on fast-moving staples & dry rations.",
        "active_by_default": True,
        "live_rss": False,
    },
    {
        "signal_id": "RSS-DENGUE-MOH",
        "factor_type": FACTOR_HEALTH_DENGUE_ALERT,
        "factor_label": "Public Health Alert",
        "headline": "Ministry of Health flags high dengue risk across Colombo & Gampaha districts following intermittent rains",
        "source": "Ada Derana / Health Ministry",
        "published": "Live Operational Feed",
        "url": "https://www.adaderana.lk/",
        "persists_days": 14,
        "lead_time_buffer_days": 0,
        "affected_families": ["MOSQUITO_CARE"],
        "direction": "UPWARD",
        "impact_summary": "Multi-week sustained demand lift on mosquito coils, citronella sprays & vaporizers.",
        "active_by_default": True,
        "live_rss": False,
    },
    {
        "signal_id": "RSS-FESTIVE-POYA",
        "factor_type": FACTOR_FESTIVAL_CALENDAR,
        "factor_label": "Holiday & Retail Cycle",
        "headline": "Upcoming Poya & long-weekend travel triggers multi-day supermarket replenishment wave",
        "source": "Lankadeepa / Retail Trade",
        "published": "Live Operational Feed",
        "url": "https://www.cbsl.gov.lk/",
        "persists_days": 5,
        "lead_time_buffer_days": 0,
        "affected_families": ["FESTIVE_BISCUITS", "BOTTLED_WATER", "DRY_RATIONS"],
        "direction": "UPWARD",
        "impact_summary": "5-day surge on biscuits, bottled water, and family rice packs across urban retail chains.",
        "active_by_default": False,
        "live_rss": False,
    },
]


def classify_news_headline(
    headline: str,
    source: str,
    published: str,
    url: str,
    idx: int,
    live_rss: bool,
) -> dict[str, Any] | None:
    """Classify a raw Sri Lankan news headline into a warehouse operational signal."""
    low = headline.lower()
    if any(k in low for k in ["port", "customs", "container", "ship", "freight", "fuel", "diesel", "highway", "landslide", "traffic", "strike"]):
        return {
            "signal_id": f"RSS-LIVE-{idx}",
            "factor_type": FACTOR_SUPPLY_PORT_DELAY,
            "factor_label": "Supply & Port Lead-Time",
            "headline": headline,
            "source": source,
            "published": published,
            "url": url,
            "persists_days": 6,
            "lead_time_buffer_days": 2,
            "affected_families": ["DRY_RATIONS", "INSTANT_NOODLES", "BOTTLED_WATER", "HOT_BEVERAGES"],
            "direction": "UPWARD",
            "impact_summary": "Supply corridor disruption: adds +2d safety stock buffer to restock orders.",
            "active_by_default": True,
            "live_rss": live_rss,
        }
    if any(k in low for k in ["dengue", "mosquito", "epidemic", "health ministry", "moh"]):
        return {
            "signal_id": f"RSS-LIVE-{idx}",
            "factor_type": FACTOR_HEALTH_DENGUE_ALERT,
            "factor_label": "Public Health Demand",
            "headline": headline,
            "source": source,
            "published": published,
            "url": url,
            "persists_days": 14,
            "lead_time_buffer_days": 0,
            "affected_families": ["MOSQUITO_CARE"],
            "direction": "UPWARD",
            "impact_summary": "Sustained multi-week demand lift on mosquito repellents, coils & sprays.",
            "active_by_default": True,
            "live_rss": live_rss,
        }
    if any(k in low for k in ["avurudu", "vesak", "poya", "festival", "holiday", "new year", "school", "cricket"]):
        return {
            "signal_id": f"RSS-LIVE-{idx}",
            "factor_type": FACTOR_FESTIVAL_CALENDAR,
            "factor_label": "Holiday & Retail Cycle",
            "headline": headline,
            "source": source,
            "published": published,
            "url": url,
            "persists_days": 5,
            "lead_time_buffer_days": 0,
            "affected_families": ["FESTIVE_BISCUITS", "BOTTLED_WATER", "DRY_RATIONS"],
            "direction": "UPWARD",
            "impact_summary": "Multi-day retail restocking lift for biscuits, water, and staple rations.",
            "active_by_default": False,
            "live_rss": live_rss,
        }
    if any(k in low for k in ["monsoon", "flood", "heavy rain", "cyclone", "met dept", "weather", "rain"]):
        # Only mark as multi-day seasonal onset if it indicates sustained system/advisory
        persists = 7 if any(w in low for w in ["monsoon", "season", "advisory", "warning", "alert", "week", "flood"]) else 2
        return {
            "signal_id": f"RSS-LIVE-{idx}",
            "factor_type": FACTOR_MONSOON_ONSET,
            "factor_label": "Weather Bulletin",
            "headline": headline,
            "source": source,
            "published": published,
            "url": url,
            "persists_days": persists,
            "lead_time_buffer_days": 0,
            "affected_families": ["RAIN_GEAR", "MOSQUITO_CARE", "HOT_BEVERAGES", "INSTANT_NOODLES"],
            "direction": "UPWARD",
            "impact_summary": (
                f"Weather news ({persists}-day expected impact) on rain gear & warm groceries."
            ),
            "active_by_default": persists >= 5,
            "live_rss": live_rss,
        }
    if any(k in low for k in ["supermarket", "retail", "price", "inflation", "discount", "promo", "consumer"]):
        return {
            "signal_id": f"RSS-LIVE-{idx}",
            "factor_type": FACTOR_RETAIL_PROMO,
            "factor_label": "Retail Market Signal",
            "headline": headline,
            "source": source,
            "published": published,
            "url": url,
            "persists_days": 5,
            "lead_time_buffer_days": 0,
            "affected_families": ["DRY_RATIONS", "FESTIVE_BISCUITS", "COLD_BEVERAGES"],
            "direction": "UPWARD",
            "impact_summary": "Retail demand shift across core packaged FMCG lines.",
            "active_by_default": False,
            "live_rss": live_rss,
        }
    return None


_RSS_CACHE: dict[str, Any] = {"fetched_at": None, "payload": None}


def fetch_live_sri_lanka_news(force_refresh: bool = False, limit: int = 6) -> dict[str, Any]:
    """Fetch and classify live Sri Lankan operational news signals via RSS."""
    now = datetime.now(timezone.utc)
    if not force_refresh and _RSS_CACHE["payload"] is not None and _RSS_CACHE["fetched_at"] is not None:
        age_sec = (now - _RSS_CACHE["fetched_at"]).total_seconds()
        if age_sec < 300:
            return _RSS_CACHE["payload"]

    signals: list[dict[str, Any]] = []
    live_connected = False

    try:
        resp = httpx.get(
            GOOGLE_NEWS_LK_RSS,
            headers={"User-Agent": "MycoSlot-Logistics-Monitor/1.0"},
            timeout=3.5,
            follow_redirects=True,
        )
        if resp.status_code == 200 and "<item>" in resp.text:
            root = ET.fromstring(resp.text)
            items = root.findall(".//item")
            seen_types: set[str] = set()
            for idx, item in enumerate(items[:24], start=1):
                raw_title = (item.findtext("title") or "").strip()
                # Google News titles often end with " - Source Name"
                parts = re.split(r"\s+-\s+", raw_title)
                headline = " - ".join(parts[:-1]) if len(parts) > 1 else raw_title
                source = parts[-1] if len(parts) > 1 else (item.findtext("source") or "Sri Lanka News")
                pub = (item.findtext("pubDate") or "Today").strip()[:22]
                link = (item.findtext("link") or "https://news.google.com/").strip()

                classified = classify_news_headline(headline, source, pub, link, idx=idx, live_rss=True)
                if classified and (classified["factor_type"] not in seen_types or len(signals) < 3):
                    seen_types.add(classified["factor_type"])
                    signals.append(classified)
                    if len(signals) >= limit:
                        break
            if signals:
                live_connected = True
    except Exception:
        pass

    # Ensure core operational factor coverage if offline or live feed returned few matches
    existing_types = {s["factor_type"] for s in signals}
    for fb in CACHED_FALLBACK_SIGNALS:
        if len(signals) >= limit:
            break
        if fb["factor_type"] not in existing_types:
            signals.append(dict(fb))
            existing_types.add(fb["factor_type"])

    payload = {
        "feed_source": "Live Google News LK RSS" if live_connected else "Cached Sri Lankan News Bulletins",
        "live_rss": live_connected,
        "fetched_at": now.isoformat(),
        "signals": signals[:limit],
    }
    _RSS_CACHE["fetched_at"] = now
    _RSS_CACHE["payload"] = payload
    return payload
