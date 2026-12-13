from . import fixtures, gno


def notifications(address, mock=False):
    result = fixtures.transactions(address) if mock else gno.transactions(address)
    items = []
    for entry in result["transactions"]:
        status = entry["status"]
        direction = entry["type"]
        if status == "failed" and direction == "receive":
            continue
        token = entry["token"]
        if status == "failed":
            title = "Transfer failed"
            detail = f'An outgoing transfer of {token["amount"]} {token["symbol"]} failed.'
        elif status == "pending":
            title = "Transfer pending"
            detail = f'{token["amount"]} {token["symbol"]} is awaiting confirmation.'
        else:
            title = {"send": "Transfer sent", "receive": "Transfer received", "swap": "Swap confirmed"}[direction]
            detail = f'{token["amount"]} {token["symbol"]} · {entry["network"]}'
        items.append({
            "id": f'{entry["hash"]}:{entry.get("message_index", 0)}:{token["symbol"]}',
            "kind": {"confirmed": "success", "pending": "pending", "failed": "failed"}[status],
            "title": title,
            "detail": detail,
            "time": entry["timestamp"],
            "read": False,
            "transactionHash": entry["hash"],
        })
    return {
        **{key: value for key, value in result.items() if key != "transactions"},
        "notifications": items,
    }


def security_activity(address, mock=False):
    result = fixtures.alerts(address) if mock else gno.alerts(address)
    return {
        **{key: value for key, value in result.items() if key != "alerts"},
        "security_activity": [
            {
                "id": alert.get("transaction_hash") or f'{alert["type"]}:{alert["detected_at"]}',
                "text": alert["description"],
                "time": alert["detected_at"],
            }
            for alert in result["alerts"]
        ],
    }
