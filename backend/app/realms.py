from datetime import datetime, timedelta

from django.conf import settings
from django.core.cache import cache

from . import gno, reviews

CALL_LIMIT = 501
MAX_WINDOW_BLOCKS = 50_000
TIP_QUERY = """
{
  latestBlockHeight
  getBlocks(where: {}, order: {height: DESC}, limit: 1) { height time chain_id }
}
"""
WINDOW_QUERY = """
query RealmActivityWindow($cutoff: Time!, $minimum: Int!, $maximum: Int!) {
  before: getBlocks(where: {time: {before: $cutoff}, height: {gt: $minimum, lt: $maximum}}, order: {height: DESC}, limit: 1) {
    height chain_id
  }
  after: getBlocks(where: {time: {after: $cutoff}, height: {gt: $minimum, lt: $maximum}}, order: {height: ASC}, limit: 1) {
    height chain_id
  }
}
"""
ACTIVITY_QUERY = """
query RealmActivity($path: String!, $minimum: Int!, $maximum: Int!, $limit: Int!) {
  getTransactions(
    where: {
      block_height: {gt: $minimum, lt: $maximum}
      messages: {value: {MsgCall: {pkg_path: {eq: $path}}}}
    }
    limit: $limit
  ) { messages { value { ... on MsgCall { pkg_path } } } }
}
"""


def indexed_window():
    data = gno.indexer(TIP_QUERY)
    tip = data["getBlocks"][0]
    height = tip["height"]
    if tip["chain_id"] != settings.GNO_NETWORK or height != data["latestBlockHeight"]:
        raise ValueError("Unverified indexer tip")
    tip_time = datetime.fromisoformat(tip["time"])
    if tip_time.tzinfo is None:
        raise ValueError("Unverified block timestamp")
    cutoff = (tip_time - timedelta(hours=24)).isoformat()
    blocks = gno.indexer(WINDOW_QUERY, {
        "cutoff": cutoff, "minimum": max(-1, height - MAX_WINDOW_BLOCKS), "maximum": height + 1,
    })
    before = blocks["before"][0]
    after = blocks["after"][0]
    if (
        before["chain_id"] != settings.GNO_NETWORK
        or after["chain_id"] != settings.GNO_NETWORK
        or before["height"] + 1 != after["height"]
        or after["height"] > height
    ):
        raise ValueError("Incomplete indexed window")
    return before["height"], height + 1, tip["time"]


def call_count(path, minimum, maximum):
    rows = gno.indexer(ACTIVITY_QUERY, {
        "path": path, "minimum": minimum, "maximum": maximum, "limit": CALL_LIMIT,
    })["getTransactions"]
    if rows is None:
        return 0
    if len(rows) >= CALL_LIMIT:
        return None
    return sum(
        (message["value"] or {}).get("pkg_path") == path
        for row in rows for message in row["messages"]
    )


def directory():
    key = f"gno:realms:{settings.GNO_NETWORK}:{settings.GNO_REVIEW_CATALOG_REALM}"
    saved = cache.get(key)
    if saved is not None:
        return saved

    entries = [{
        "path": reviews.REALM_PATH,
        "name": "Wrapped GNOT",
        "description": "Wrap or unwrap native GNOT on Gno.land.",
    }]
    if settings.GNO_REVIEW_CATALOG_REALM and settings.GNO_REVIEW_CATALOG_REALM != reviews.REALM_PATH:
        entries.append({
            "path": settings.GNO_REVIEW_CATALOG_REALM,
            "name": "ZetaWallet review catalog",
            "description": "Publishes the supported wallet review entry.",
        })
    try:
        window = indexed_window()
    except (gno.DataUnavailable, KeyError, IndexError, TypeError, ValueError, OverflowError):
        window = None
    for entry in entries:
        entry.update(verified=False, functions=[], calls24h=None)
        try:
            functions = gno.module_query("vm/qfuncs", entry["path"])
            names = [function["FuncName"] for function in functions]
            if names and all(isinstance(name, str) for name in names):
                entry.update(verified=True, functions=names)
        except (gno.DataUnavailable, KeyError, TypeError):
            pass
        if window:
            try:
                entry["calls24h"] = call_count(entry["path"], window[0], window[1])
            except (gno.DataUnavailable, KeyError, TypeError, ValueError):
                pass

    result = {
        "network": settings.GNO_NETWORK,
        "callsAsOf": window[2] if window else None,
        "realms": entries,
    }
    cache.set(key, result, timeout=60)
    return result
