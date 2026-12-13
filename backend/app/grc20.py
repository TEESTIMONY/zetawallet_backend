import base64
import json
import re
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

from . import gno, reviews

WUGNOT = "wugnot"
DECIMALS = 6
APPROVAL_BLOCKS = 50_000
APPROVAL_TX_LIMIT = 25
MAX_SPENDERS = 8
APPROVAL_QUERY = """
query DirectWugnotApprovals($owner: String!, $realm: String!, $min: Int!, $max: Int!, $limit: Int!) {
  getTransactions(
    where: {
      block_height: {gt: $min, lt: $max}
      success: {eq: true}
      messages: {value: {MsgCall: {
        caller: {eq: $owner}, pkg_path: {eq: $realm}, func: {eq: "Approve"}
      }}}
    }
    order: {heightAndIndex: DESC}
    limit: $limit
  ) {
    block_height
    messages { value { ... on MsgCall { caller pkg_path func args } } }
  }
}
"""


def realm_amount(function, *addresses):
    args = ",".join(json.dumps(address) for address in addresses)
    raw = gno.module_query("vm/qeval_json", f"{reviews.REALM_PATH}.{function}({args})")
    try:
        values = raw["results"] if isinstance(raw, dict) else raw
        if len(values) != 1:
            raise ValueError("Unexpected result count")
        result = values[0]
        if result["T"] != {"@type": "/gno.PrimitiveType", "value": "1024"} or "V" in result:
            raise ValueError("Unexpected result type")
        if "N" not in result:
            return 0
        data = base64.b64decode(result["N"], validate=True)
        value = int.from_bytes(data, "little", signed=True)
        if len(data) != 8 or value < 0:
            raise ValueError("Unexpected amount")
        return value
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not verify the Wrapped GNOT amount.") from exc


def display_amount(base_units):
    whole, fraction = divmod(base_units, 10**DECIMALS)
    return f"{whole}.{fraction:06d}".rstrip("0").rstrip(".")


def add_wrapped_balance(result, address):
    try:
        base_units = realm_amount("BalanceOf", address)
    except gno.DataUnavailable:
        result["availability"]["wugnot"] = "unavailable"
        return result
    result["availability"]["wugnot"] = "current"
    if base_units > 0:
        result["tokens"].append({
            "name": "Wrapped GNOT",
            "symbol": WUGNOT,
            "balance": display_amount(base_units),
            "contract_address": reviews.REALM_PATH,
            "contract": reviews.REALM_PATH,
            "network": settings.GNO_NETWORK,
            "decimals": DECIMALS,
            "color": None,
            "verified": True,
            "logo": None,
            "usd_price": None,
            "usd_value": None,
            "price_change_24h_pct": None,
        })
    return result


def discover_spenders(address):
    try:
        tip = int(gno.indexer("{ latestBlockHeight }")["latestBlockHeight"])
        first = max(1, tip - APPROVAL_BLOCKS + 1)
        data = gno.indexer(APPROVAL_QUERY, {
            "owner": address, "realm": reviews.REALM_PATH, "min": first - 1,
            "max": tip + 1, "limit": APPROVAL_TX_LIMIT,
        })
        rows = data["getTransactions"]
        if rows is None:
            rows = []
        candidates = {}
        for row in rows:
            for message in reversed(row["messages"]):
                value = message["value"] or {}
                if (
                    value.get("caller") != address or value.get("pkg_path") != reviews.REALM_PATH
                    or value.get("func") != "Approve"
                ):
                    continue
                args = value["args"]
                if (
                    not isinstance(args, list) or len(args) != 2
                    or not isinstance(args[0], str) or not gno.valid_address(args[0])
                    or not isinstance(args[1], str) or not re.fullmatch(r"[0-9]{1,19}", args[1])
                ):
                    raise ValueError("Unexpected indexed Approve arguments")
                candidates.setdefault(args[0], (row["block_height"], int(args[1])))
        return list(candidates.items())[:MAX_SPENDERS], {
            "type": "recent_direct_wugnot_approvals",
            "from_block": first,
            "through_block": tip,
            "limit_reached": len(rows) >= APPROVAL_TX_LIMIT or len(candidates) > MAX_SPENDERS,
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not discover indexed Wrapped GNOT approvals.") from exc


def verify_approval_rpc(minimum_height):
    try:
        status = gno.request_json(f"{settings.GNO_RPC_URL}/status")["result"]
        sync = status["sync_info"]
        if (
            status["node_info"]["network"] != settings.GNO_NETWORK
            or sync["catching_up"] is not False
            or int(sync["latest_block_height"]) < minimum_height
        ):
            raise ValueError("Approval RPC is behind the indexed approval")
    except (gno.DataUnavailable, KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not verify a current allowance view.") from exc


def approvals(address):
    spenders, coverage = discover_spenders(address)
    if spenders:
        verify_approval_rpc(max(height for _, (height, _) in spenders))
    with ThreadPoolExecutor(max_workers=4) as pool:
        values = list(pool.map(
            lambda spender: realm_amount("Allowance", address, spender),
            (spender for spender, _ in spenders),
        ))
    active = []
    for (spender, (height, grant_amount)), value in zip(spenders, values, strict=True):
        if not grant_amount and value:
            raise gno.DataUnavailable("The current allowance conflicts with the latest indexed revoke.")
        if value:
            active.append((spender, height, value))
    try:
        times = gno.block_times([{"block_height": height} for _, height, _ in active])
    except (gno.DataUnavailable, KeyError, TypeError, ValueError):
        times = {}
    items = []
    for spender, height, value in active:
        items.append({
            "id": f"{WUGNOT}:{spender}",
            "token": WUGNOT,
            "tokenContract": reviews.REALM_PATH,
            "spender": spender,
            "spenderName": None,
            "verified": False,
            "amount": display_amount(value),
            "unlimited": False,
            "grantedAt": times.get(height),
            "lastUsed": None,
            "network": settings.GNO_NETWORK,
            "risk": {"level": "review", "note": "Review advised. Spender reputation is unverified."},
        })
    return {
        **gno.wallet_response(address, "gno_indexer_rpc"),
        "approvals": items,
        "coverage": coverage,
    }
