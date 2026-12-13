import re
from uuid import UUID

from django.conf import settings

from . import gno

REALM_PATH = "gno.land/r/gnoland/wugnot"
FUNCTION = "Deposit"
DOCUMENTATION = "https://docs.gno.land/users/interact-with-gnokey/#call"
MIN_DEPOSIT_AMOUNT = 1000
MAX_COIN_AMOUNT = 2**63 - 1


class InvalidProposal(ValueError):
    pass


def validate(proposal):
    if not isinstance(proposal, dict) or set(proposal) != {"request_id", "network_id", "sender", "call"}:
        raise InvalidProposal("Provide request_id, network_id, sender, and call.")
    try:
        UUID(proposal["request_id"])
    except (AttributeError, TypeError, ValueError) as exc:
        raise InvalidProposal("request_id must be a UUID string.") from exc
    if not isinstance(proposal["network_id"], str):
        raise InvalidProposal("network_id must be a string.")
    sender = proposal["sender"]
    if not isinstance(sender, str) or not gno.valid_address(sender):
        raise InvalidProposal("sender must be a valid lowercase Gno.land address.")
    call = proposal["call"]
    if not isinstance(call, dict) or set(call) != {"realm_path", "function", "args", "attached_coins"}:
        raise InvalidProposal("Provide realm_path, function, args, and attached_coins in call.")
    if not all(isinstance(call[key], str) and 0 < len(call[key]) <= 128 for key in ("realm_path", "function")):
        raise InvalidProposal("realm_path and function must be strings of up to 128 characters.")
    if not isinstance(call["args"], list) or not isinstance(call["attached_coins"], list):
        raise InvalidProposal("args and attached_coins must be arrays.")
    return call


def deposit_exported():
    functions = gno.module_query("vm/qfuncs", REALM_PATH)
    if not isinstance(functions, list):
        raise gno.DataUnavailable("Could not verify the exported Realm signature.")
    for entry in functions:
        if not isinstance(entry, dict) or entry.get("FuncName") != FUNCTION:
            continue
        params = entry.get("Params")
        # Current Gno interrealm functions declare an implicit realm context.
        return params in (None, []) or (
            isinstance(params, list) and len(params) == 1
            and isinstance(params[0], dict)
            and params[0].get("Name") == "cur"
            and ".uverse.realm" in str(params[0].get("Type", ""))
        )
    return False


def deposit_catalog():
    catalog = {
        "source": "curated",
        "documentation": DOCUMENTATION,
        "signatureSource": "vm/qfuncs",
    }
    realm = settings.GNO_REVIEW_CATALOG_REALM
    if not realm:
        return catalog

    payload = gno.module_query("vm/qrender", f"{realm}:deposit.json")
    if payload == {"error": "entry_not_found"}:
        return None
    try:
        revision = payload["revision"]
        entry = payload["entry"]
        if (
            not isinstance(revision, str) or not re.fullmatch(r"[1-9][0-9]{0,17}", revision)
            or entry["realm_path"] != REALM_PATH
            or entry["function"] != FUNCTION
            or entry["arguments"] != []
            or entry["payment"] != {"denom": "ugnot", "required": True, "minimum": str(MIN_DEPOSIT_AMOUNT)}
            or not isinstance(entry["effect"], str)
            or not 0 < len(entry["effect"]) <= 256
            or entry["documentation"] != DOCUMENTATION
        ):
            raise ValueError("Catalog entry does not match the supported action")
    except (KeyError, TypeError, ValueError) as exc:
        raise gno.DataUnavailable("Could not verify the on-chain catalog entry.") from exc
    return {
        **catalog,
        "source": "on_chain",
        "realm": realm,
        "revision": revision,
        "effect": entry["effect"],
    }


def review(proposal):
    call = validate(proposal)
    response = {
        "request_id": proposal["request_id"],
        "proposal": proposal,
        "review_status": "unsupported",
        "network": {"id": settings.GNO_NETWORK, "verified": False},
        "checks": [],
        "cautions": [],
        "unknowns": [],
    }
    if (
        proposal["network_id"] != settings.GNO_NETWORK
        or call["realm_path"] != REALM_PATH
        or call["function"] != FUNCTION
    ):
        response["explanation"] = "This network or Realm action is outside the review catalog."
        return response, 200
    if call["args"]:
        raise InvalidProposal("Deposit takes no user-supplied arguments.")
    coins = call["attached_coins"]
    if len(coins) != 1 or not isinstance(coins[0], dict) or set(coins[0]) != {"denom", "amount"}:
        raise InvalidProposal("Deposit requires one attached coin entry with denom and amount.")
    coin = coins[0]
    amount = coin["amount"]
    if (
        coin["denom"] != "ugnot" or not isinstance(amount, str)
        or not re.fullmatch(r"[1-9][0-9]{0,18}", amount)
        or not MIN_DEPOSIT_AMOUNT <= int(amount) <= MAX_COIN_AMOUNT
    ):
        raise InvalidProposal("Attach at least 1000ugnot as a decimal integer string within the int64 range.")
    try:
        network = gno.network_status()
        if network["status"] != "connected" or not deposit_exported():
            raise gno.DataUnavailable("Could not verify the Onyx network and Deposit signature.")
        catalog = deposit_catalog()
    except gno.DataUnavailable:
        response.update(
            review_status="unavailable",
            explanation="The live Onyx Realm review could not be verified. Retry before signing.",
            unknowns=["Live Realm signature or catalog entry"],
        )
        return response, 503
    if catalog is None:
        response["explanation"] = "This action is disabled in the on-chain review catalog."
        return response, 200
    response.update(
        review_status="supported",
        network={"id": settings.GNO_NETWORK, "verified": True, "source": network["source"]},
        checks=[
            {"rule_id": "REALM_SIGNATURE", "status": "passed", "evidence": ["call.realm_path", "call.function", "call.args"]},
            {"rule_id": "ATTACHED_UGNOT", "status": "passed", "evidence": ["call.attached_coins"]},
        ],
        catalog=catalog,
        explanation=(
            f"This proposal attaches {amount} ugnot to Deposit. "
            "The documented action wraps the attached native GNOT into wugnot."
        ),
        unknowns=["Execution outcome", "Actual fee", "Sender's spendable balance"],
    )
    return response, 200
