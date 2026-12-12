from datetime import date, timedelta
from decimal import Decimal

DEMO_ADDRESS = "DemoWallet01"
DEMO_CONTRACT = "demo-token-contract"
DEMO_PEER = "DemoCounterparty"
DEMO_NETWORK = "demo-network"
AS_OF = date(2026, 12, 10)
TOTAL_USD = Decimal("300.00")


def tokens(address: str) -> dict:
    return {
        "address": address,
        "source": "mock",
        "tokens": [
            {
                "name": "Demo Coin",
                "symbol": "DCOIN",
                "balance": "20.0",
                "contract_address": None,
                "contract": None,
                "network": DEMO_NETWORK,
                "decimals": 6,
                "color": "#5865F2",
                "verified": False,
                "logo": None,
                "usd_price": "2.50",
                "usd_value": "50.00",
                "price_change_24h_pct": "-1.25",
            },
            {
                "name": "Demo Token",
                "symbol": "DTKN",
                "balance": "1000.0",
                "contract_address": DEMO_CONTRACT,
                "contract": DEMO_CONTRACT,
                "network": DEMO_NETWORK,
                "decimals": 6,
                "color": "#10B981",
                "verified": False,
                "logo": None,
                "usd_price": "0.25",
                "usd_value": "250.00",
                "price_change_24h_pct": "3.50",
            },
        ],
    }


def transactions(address: str) -> dict:
    return {
        "address": address,
        "source": "mock",
        "transactions": [
            {
                "hash": "demo-tx-003",
                "type": "swap",
                "token": {"symbol": "DCOIN", "amount": "2.0"},
                "received_token": {"symbol": "DTKN", "amount": "20.0"},
                "sender": address,
                "recipient": "DemoSwapContract",
                "network": DEMO_NETWORK,
                "status": "confirmed",
                "timestamp": "2026-12-10T12:00:00Z",
                "gas_fee": {"symbol": "DCOIN", "amount": "0.002"},
            },
            {
                "hash": "demo-tx-002",
                "type": "receive",
                "token": {"symbol": "DTKN", "amount": "100.0"},
                "received_token": None,
                "sender": DEMO_PEER,
                "recipient": address,
                "network": DEMO_NETWORK,
                "status": "confirmed",
                "timestamp": "2026-12-09T12:00:00Z",
                "gas_fee": {"symbol": "DCOIN", "amount": "0.002"},
            },
            {
                "hash": "demo-tx-001",
                "type": "send",
                "token": {"symbol": "DCOIN", "amount": "1.0"},
                "received_token": None,
                "sender": address,
                "recipient": DEMO_PEER,
                "network": DEMO_NETWORK,
                "status": "pending",
                "timestamp": "2026-12-08T12:00:00Z",
                "gas_fee": None,
            },
        ],
    }


def portfolio(address: str) -> dict:
    snapshots = [
        {
            "date": (AS_OF - timedelta(days=days_ago)).isoformat(),
            "value_usd": str(TOTAL_USD - Decimal("2.00") * days_ago),
        }
        for days_ago in range(29, -1, -1)
    ]
    return {
        "address": address,
        "source": "mock",
        "total_value_usd": str(TOTAL_USD),
        "as_of": AS_OF.isoformat(),
        "daily_snapshots": snapshots,
        "charts": {
            "last_7_days": snapshots[-7:],
            "last_30_days": snapshots,
        },
    }


def alerts(address: str) -> dict:
    return {
        "address": address,
        "source": "mock",
        "alerts": [
            {
                "type": "price_change",
                "severity": "low",
                "token_symbol": "DTKN",
                "contract_address": DEMO_CONTRACT,
                "description": "Demo Token rose 3.50% over the last 24 hours.",
                "recommended_action": "Review recent price activity.",
                "detected_at": "2026-12-10T09:00:00Z",
            }
        ],
    }
