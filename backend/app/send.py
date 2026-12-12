import base64
import re

from django.conf import settings

from . import gno

SIMPLE_TRANSFER_GAS_WANTED = 2_000_000
HEX_HASH = re.compile(r"(?:0[xX])?([0-9a-fA-F]{64})")
BASE64_HASH = re.compile(r"[A-Za-z0-9+/]{43}=")
TX_QUERY = """
query TransferStatus($hash: String!) {
  getTransactions(where: {hash: {eq: $hash}}, limit: 1) {
    hash block_height success
  }
}
"""


def fee_estimate():
    try:
        gas_price = gno.module_query("auth/gasprice")
        gas = int(gas_price["gas"])
        price = gno.COIN.fullmatch(gas_price["price"])
        if gas <= 0 or not price or price[2] != "ugnot" or int(price[1]) <= 0:
            raise ValueError("Invalid gas price")
        amount = (SIMPLE_TRANSFER_GAS_WANTED * int(price[1]) + gas - 1) // gas
        fee = next(gno.parse_coins(f"{amount}ugnot"))["amount"]
    except (KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not read the current Gno gas price.") from exc
    return {
        "fee": fee,
        "feeUsd": None,
        "symbol": "GNOT",
        "network": settings.GNO_NETWORK,
        "gasWanted": SIMPLE_TRANSFER_GAS_WANTED,
        "estimateType": "minimum_for_simple_transfer",
        "source": "gno_rpc",
    }


def normalize_hash(value):
    match = HEX_HASH.fullmatch(value)
    if match:
        return bytes.fromhex(match[1])
    if BASE64_HASH.fullmatch(value):
        digest = base64.b64decode(value, validate=True)
        if len(digest) == 32 and base64.b64encode(digest).decode() == value:
            return digest
    return None


def transaction_status(digest):
    encoded = base64.b64encode(digest).decode()
    response = {
        "hash": digest.hex().upper(),
        "network": settings.GNO_NETWORK,
        "status": "unknown",
        "blockHeight": None,
        "source": "gno_indexer",
    }
    try:
        rows = gno.indexer(TX_QUERY, {"hash": encoded})["getTransactions"]
        if rows == []:
            return response
        tx = rows[0]
        height = int(tx["block_height"])
        if tx["hash"] != encoded or type(tx["success"]) is not bool or height < 0:
            raise ValueError("Unexpected indexer result")
    except gno.IndexerQueryError as exc:
        if exc.errors == [{"message": "item not found in storage", "path": ["getTransactions"]}]:
            return response
        raise
    except (IndexError, KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not verify the indexed transaction.") from exc
    return {
        **response,
        "status": "success" if tx["success"] else "failed",
        "blockHeight": height,
    }
