import base64
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

COIN = re.compile(r"([0-9]+)([a-z][a-z0-9/]*)")
BECH32_ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
GNO_ADDRESS = re.compile(rf"g1[{BECH32_ALPHABET}]{{38}}")
MAX_INDEXED_BLOCK_AGE_SECONDS = 120
BALANCE_SNAPSHOT_SECONDS = 300
BALANCE_ACTIVITY_CACHE_SECONDS = 30
BECH32_GENERATORS = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)


class DataUnavailable(Exception):
    pass


class IndexerQueryError(DataUnavailable):
    def __init__(self, errors):
        super().__init__("Wallet data provider is unavailable.")
        self.errors = errors


def valid_address(address):
    if not GNO_ADDRESS.fullmatch(address):
        return False
    # HRP expansion for "g" followed by the data and checksum.
    values = [ord("g") >> 5, 0, ord("g") & 31]
    values.extend(BECH32_ALPHABET.index(char) for char in address[2:])
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for bit, generator in enumerate(BECH32_GENERATORS):
            if (top >> bit) & 1:
                checksum ^= generator
    return checksum == 1


def request_json(url, payload=None):
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=5) as response:
            result = json.loads(response.read(2_000_000))
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError("Upstream returned an error")
        if result.get("errors"):
            raise IndexerQueryError(result["errors"])
        return result
    except (OSError, ValueError) as exc:
        raise DataUnavailable("Wallet data provider is unavailable.") from exc


def network_status():
    response = {
        "name": settings.GNO_NETWORK_NAME,
        "rpc": settings.GNO_PUBLIC_RPC_URL,
        "chainId": settings.GNO_NETWORK,
        "status": "unreachable",
        "latestBlock": None,
        "source": None,
        "rpcStatus": "unverified",
    }
    try:
        status = request_json(f"{settings.GNO_RPC_URL}/status")["result"]
        sync = status["sync_info"]
        height = int(sync["latest_block_height"])
        if (
            status["node_info"]["network"] == settings.GNO_NETWORK
            and sync["catching_up"] is False
            and height > 0
        ):
            response.update(
                status="connected", latestBlock=height, source="gno_rpc", rpcStatus="connected"
            )
    except (DataUnavailable, KeyError, TypeError, ValueError):
        height = latest_indexed_block()
        if height is not None:
            response.update(status="connected", latestBlock=height, source="gno_indexer")
    return response


def latest_indexed_block():
    query = """
        {
          latestBlockHeight
          getBlocks(where: {}, order: {height: DESC}, limit: 1) {
            height time chain_id
          }
        }
    """
    try:
        data = indexer(query)
        block = data["getBlocks"][0]
        height = int(block["height"])
        timestamp = datetime.fromisoformat(block["time"])
        age = (datetime.now(timezone.utc) - timestamp).total_seconds()
        if (
            block["chain_id"] == settings.GNO_NETWORK
            and height == int(data["latestBlockHeight"])
            and height > 0
            and 0 <= age <= MAX_INDEXED_BLOCK_AGE_SECONDS
        ):
            return height
    except (DataUnavailable, IndexError, KeyError, TypeError, ValueError):
        pass
    return None


def parse_coins(coins):
    if not isinstance(coins, str):
        raise ValueError("Invalid coin payload")
    for coin in coins.split(",") if coins else ():
        match = COIN.fullmatch(coin)
        if not match:
            raise ValueError("Invalid coin")
        amount, denom = match.groups()
        if denom == "ugnot":
            whole, fractional = divmod(int(amount), 1_000_000)
            amount = f"{whole}.{fractional:06d}".rstrip("0").rstrip(".")
            yield {"symbol": "GNOT", "amount": amount}
        else:
            yield {"symbol": denom, "amount": amount}


def module_query(query_path, data=None):
    params = {"path": json.dumps(query_path)}
    if data is not None:
        params["data"] = "0x" + data.encode().hex()
    path = urlencode(params)
    payload = request_json(f"{settings.GNO_RPC_URL}/abci_query?{path}")
    try:
        response = payload["result"]["response"]["ResponseBase"]
        if response["Error"] is not None:
            raise ValueError("Bank query failed")
        return json.loads(base64.b64decode(response["Data"], validate=True))
    except (KeyError, TypeError, ValueError) as exc:
        raise DataUnavailable("Could not read Gno module data.") from exc


def spendable_account(address):
    try:
        account = module_query(f"bank/spendable/{address}")
        # The coins field is total holdings. The spendable field excludes locks.
        return account, list(parse_coins(account["coins"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise DataUnavailable("Could not read wallet balances.") from exc


def balance(address):
    account = None
    try:
        coins = list(parse_coins(module_query(f"bank/balances/{address}")))
    except (DataUnavailable, ValueError):
        account, coins = spendable_account(address)
    if coins:
        return coins

    activity = balance_activity(address)
    receipt = activity["latest_incoming_transfer"] if activity is not None else None
    if receipt is None:
        return coins

    # An empty bank/balances response carries no block timestamp. If there is
    # an indexed receipt, confirm a bank view newer than that receipt first.
    if account is None:
        account, coins = spendable_account(address)
    try:
        receipt_time = datetime.fromisoformat(receipt["timestamp"]).timestamp()
        block_time = int(account["block_time"])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise DataUnavailable("Could not verify the bank view against recent activity.") from exc
    if block_time <= receipt_time:
        raise DataUnavailable("The bank view has not caught up to the indexed receipt.")
    return coins


def balance_snapshot(address):
    key = f"gno:wallet-balance:{settings.GNO_NETWORK}:{address}"
    try:
        coins = balance(address)
    except DataUnavailable:
        saved = cache.get(key)
        if saved is None:
            raise
        return {**saved, "status": "last_verified", "source": "gno_rpc_cache"}

    snapshot = {
        "coins": coins,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "status": "current",
        "source": "gno_rpc",
    }
    cache.set(key, snapshot, timeout=BALANCE_SNAPSHOT_SECONDS)
    return snapshot


def balance_activity(address):
    key = f"gno:balance-activity:{settings.GNO_NETWORK}:{address}"
    saved = cache.get(key)
    if saved is not None:
        return saved
    try:
        entries, coverage = transfers(address)
    except DataUnavailable:
        return None
    latest = next(
        (
            entry for entry in entries
            if entry["type"] == "receive" and entry["status"] == "confirmed"
        ),
        None,
    )
    activity = {
        "source": "gno_indexer",
        "latest_incoming_transfer": latest,
        "coverage": coverage,
    }
    cache.set(key, activity, timeout=BALANCE_ACTIVITY_CACHE_SECONDS)
    return activity


def wallet_response(address, source):
    return {"address": address, "source": source, "network": settings.GNO_NETWORK}


def tokens(address):
    snapshot = balance_snapshot(address)
    return {
        **wallet_response(address, snapshot["source"]),
        "balance_verified_at": snapshot["verified_at"],
        "tokens": [
            {
                "name": "Gno.land" if coin["symbol"] == "GNOT" else coin["symbol"],
                "symbol": coin["symbol"],
                "balance": coin["amount"],
                "contract_address": None,
                "contract": None,
                "network": settings.GNO_NETWORK,
                "decimals": 6 if coin["symbol"] == "GNOT" else None,
                "color": "#5865F2" if coin["symbol"] == "GNOT" else None,
                "logo": None,
                "usd_price": None,
                "usd_value": None,
                "price_change_24h_pct": None,
            }
            for coin in snapshot["coins"]
        ],
        "availability": {
            "coverage": "bank_balances",
            "balance": snapshot["status"],
            "usd_pricing": "unavailable",
        },
    }


def portfolio(address):
    snapshot = balance_snapshot(address)
    return {
        **wallet_response(address, snapshot["source"]),
        "balance_verified_at": snapshot["verified_at"],
        "total_value_usd": None,
        "as_of": snapshot["verified_at"][:10],
        "daily_snapshots": [],
        "charts": {"last_7_days": [], "last_30_days": []},
        "balances": snapshot["coins"],
        "availability": {
            "balance": snapshot["status"],
            "usd_pricing": "unavailable",
            "usd_history": "unavailable",
        },
    }


HISTORY_BLOCKS = 10_000
HISTORY_LIMIT = 50
TRANSFER_QUERY = """
query WalletTransfers($address: String!, $minimum: Int!, $maximum: Int!, $limit: Int!) {
  getTransactions(
    where: {
      block_height: {gt: $minimum, lt: $maximum}
      _or: [
        {messages: {value: {BankMsgSend: {from_address: {eq: $address}}}}}
        {messages: {value: {BankMsgSend: {to_address: {eq: $address}}}}}
      ]
    }
    order: {heightAndIndex: DESC}
    limit: $limit
  ) {
    hash
    block_height
    success
    gas_fee { amount denom }
    messages { value { ... on BankMsgSend { from_address to_address amount } } }
  }
}
"""


def indexer(query, variables=None):
    return request_json(
        settings.GNO_INDEXER_URL, {"query": query, "variables": variables or {}}
    )["data"]


def block_times(rows):
    heights = {int(row["block_height"]) for row in rows}
    if not heights:
        return {}
    filters = " ".join(f"{{height: {{eq: {height}}}}}" for height in sorted(heights))
    query = """
        { getBlocks(where: {_or: [%s]}, limit: %d) { height time chain_id } }
    """ % (filters, len(heights))
    blocks = indexer(query)["getBlocks"]
    return {
        block["height"]: block["time"]
        for block in blocks
        if block["chain_id"] == settings.GNO_NETWORK
    }


def transfers(address, limit=HISTORY_LIMIT):
    try:
        tip = int(indexer("{ latestBlockHeight }")["latestBlockHeight"])
        first = max(1, tip - HISTORY_BLOCKS + 1)
        rows = indexer(
            TRANSFER_QUERY,
            {"address": address, "minimum": first - 1, "maximum": tip + 1, "limit": limit},
        )["getTransactions"]
        if rows is None:
            rows = []
        times = block_times(rows)
        entries = []
        for row in rows:
            digest = base64.b64decode(row["hash"], validate=True).hex().upper()
            fee = row["gas_fee"]
            fee_amount = next(parse_coins(f'{fee["amount"]}{fee["denom"]}')) if fee else None
            for message_index, message in enumerate(row["messages"]):
                value = message["value"]
                if not value or address not in (value["from_address"], value["to_address"]):
                    continue
                for token in parse_coins(value["amount"]):
                    entries.append({
                        "hash": digest,
                        "message_index": message_index,
                        "type": "send" if value["from_address"] == address else "receive",
                        "token": token,
                        "received_token": None,
                        "sender": value["from_address"],
                        "recipient": value["to_address"],
                        "network": settings.GNO_NETWORK,
                        "status": "confirmed" if row["success"] else "failed",
                        "timestamp": times[row["block_height"]],
                        "gas_fee": fee_amount,
                    })
        coverage = {
            "type": "bank_transfers",
            "from_block": first,
            "through_block": tip,
            "transaction_limit": limit,
            "limit_reached": len(rows) == limit,
        }
        return entries, coverage
    except (KeyError, TypeError, ValueError, StopIteration) as exc:
        raise DataUnavailable("Could not read indexed wallet transactions.") from exc


def transactions(address):
    entries, coverage = transfers(address)
    return {
        **wallet_response(address, "gno_indexer"),
        "transactions": entries,
        "coverage": coverage,
    }


def alerts(address):
    entries, coverage = transfers(address)
    alerts_by_hash = {}
    for entry in entries:
        if entry["type"] == "send" and entry["status"] == "failed":
            alerts_by_hash.setdefault(entry["hash"], {
                "type": "failed_transfer",
                "severity": "low",
                "token_symbol": entry["token"]["symbol"],
                "contract_address": None,
                "transaction_hash": entry["hash"],
                "description": "Review advised. An outgoing bank transfer failed on-chain.",
                "risk": {"level": "review", "note": "Review advised"},
                "recommended_action": "Review the transaction details before retrying.",
                "detected_at": entry["timestamp"],
            })
    return {
        **wallet_response(address, "gno_indexer"),
        "alerts": list(alerts_by_hash.values()),
        "coverage": {**coverage, "alert_types": ["failed_transfer"]},
    }
