from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .gno import DataUnavailable, IndexerQueryError

ADDRESS = "g1manfred47kzduec920z88wfr64ylksmdcedlf5"


@override_settings(
    WALLET_DATA_MODE="live",
    GNO_NETWORK="onyx-1",
    GNO_NETWORK_NAME="Onyx",
    CORS_ALLOWED_ORIGINS=[
        "http://localhost:5173",
        "https://zetawallet.vercel.app",
    ],
)
class PhaseOneContractTests(SimpleTestCase):
    def test_native_token_metadata_and_network_aliases(self):
        url = f"/wallet/{ADDRESS}/tokens"
        with patch("app.gno.balance", return_value=[{"symbol": "GNOT", "amount": "1.25"}]):
            for suffix in ("", "?network=gno", "?network=onyx-1"):
                with self.subTest(suffix=suffix):
                    response = self.client.get(url + suffix)
                    self.assertEqual(response.status_code, 200)
                    token = response.json()["tokens"][0]
                    self.assertEqual(token["balance"], "1.25")
                    self.assertEqual(token["network"], "onyx-1")
                    self.assertEqual(token["decimals"], 6)
                    self.assertIsNone(token["contract_address"])
                    self.assertIsNone(token["usd_price"])

    def test_unsupported_network_for_all_wallet_routes(self):
        for endpoint in ("tokens", "transactions", "portfolio", "alerts"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(f"/wallet/{ADDRESS}/{endpoint}?network=ethereum")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "unsupported_network")

    @patch("app.gno.request_json")
    def test_network_health_checks_chain_and_sync_status(self, request_json):
        for chain, catching_up, height, expected in (
            ("onyx-1", False, "123", 200),
            ("wrong-chain", False, "123", 503),
            ("onyx-1", True, "123", 503),
            ("onyx-1", False, "invalid", 503),
        ):
            with self.subTest(chain=chain, catching_up=catching_up, height=height):
                request_json.return_value = {"result": {
                    "node_info": {"network": chain},
                    "sync_info": {"catching_up": catching_up, "latest_block_height": height},
                }}
                response = self.client.get("/gno/network")
                self.assertEqual(response.status_code, expected)
                self.assertEqual(response.json()["latestBlock"], 123 if expected == 200 else None)

        request_json.side_effect = DataUnavailable("offline")
        response = self.client.get("/gno/network")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "unreachable")

    @patch("app.gno.indexer")
    @patch("app.gno.request_json", side_effect=DataUnavailable("RPC offline"))
    def test_indexer_fallback_requires_a_fresh_matching_tip(self, request_json, indexer):
        now = datetime.now(timezone.utc)
        for chain, height, age, expected in (
            ("onyx-1", 123, 5, 200),
            ("wrong-chain", 123, 5, 503),
            ("onyx-1", 122, 5, 503),
            ("onyx-1", 123, 180, 503),
        ):
            with self.subTest(chain=chain, height=height, age=age):
                indexer.return_value = {
                    "latestBlockHeight": 123,
                    "getBlocks": [{
                        "height": height,
                        "time": (now - timedelta(seconds=age)).isoformat(),
                        "chain_id": chain,
                    }],
                }
                response = self.client.get("/gno/network")
                self.assertEqual(response.status_code, expected)
                self.assertEqual(response.json()["rpcStatus"], "unverified")
                self.assertEqual(response.json()["source"], "gno_indexer" if expected == 200 else None)
                self.assertEqual(response.json()["latestBlock"], 123 if expected == 200 else None)

    def test_preflight_allowed_for_the_frontend_origins(self):
        for origin in ("http://localhost:5173", "https://zetawallet.vercel.app"):
            for path in ("/gno/network", f"/wallet/{ADDRESS}/tokens"):
                with self.subTest(origin=origin, path=path):
                    response = self.client.options(
                        path,
                        HTTP_ORIGIN=origin,
                        HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response["Access-Control-Allow-Origin"], origin)


@override_settings(GNO_NETWORK="onyx-1", CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
class PhaseTwoSendTests(SimpleTestCase):
    @patch("app.gno.module_query", return_value={"gas": "3", "price": "1ugnot"})
    def test_fee_uses_live_rate_and_rounds_up(self, query):
        response = self.client.get("/fees?network=gno&token=GNOT")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fee"], "0.666667")
        self.assertIsNone(response.json()["feeUsd"])
        query.assert_called_once_with("auth/gasprice")

    @patch("app.gno.module_query", side_effect=DataUnavailable("RPC offline"))
    def test_fee_failure_does_not_supply_a_fake_quote(self, query):
        response = self.client.get("/fees")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "fee_unavailable")

    def test_risk_marks_valid_address_for_review_and_rejects_invalid_format(self):
        url = f"/address/{ADDRESS}/risk?network=onyx-1"
        response = self.client.get(url, HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["level"], "review")
        self.assertEqual(response.json()["checks"]["reputation"], "unavailable")
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://localhost:5173")
        self.assertEqual(self.client.get("/address/bad/risk").status_code, 422)

    @patch("app.gno.indexer")
    def test_transaction_status_distinguishes_missing_and_failed(self, indexer):
        import base64
        from urllib.parse import quote

        digest = bytes.fromhex("ff" * 32)
        encoded = base64.b64encode(digest).decode()
        path = f"/tx/{quote(encoded, safe='')}"
        for rows, code, status in (
            ([], 404, "unknown"),
            ([{"hash": encoded, "block_height": 125, "success": False}], 200, "failed"),
            ([{"hash": encoded, "block_height": 125, "success": True}], 200, "success"),
        ):
            with self.subTest(status=status):
                indexer.return_value = {"getTransactions": rows}
                result = self.client.get(path)
                self.assertEqual(result.status_code, code)
                self.assertEqual(result.json()["status"], status)
                self.assertEqual(result.json()["hash"], digest.hex().upper())
        indexer.side_effect = IndexerQueryError([
            {"message": "item not found in storage", "path": ["getTransactions"]},
        ])
        self.assertEqual(self.client.get(path).status_code, 404)
        indexer.side_effect = IndexerQueryError([{"message": "database offline"}])
        self.assertEqual(self.client.get(path).status_code, 503)
        self.assertEqual(self.client.get("/tx/not-a-hash").status_code, 422)

    def test_send_routes_reject_unsupported_networks_and_tokens(self):
        for route in ("/fees", f"/address/{ADDRESS}/risk", "/tx/hash"):
            with self.subTest(route=route):
                response = self.client.get(f"{route}?network=ethereum")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "unsupported_network")
        response = self.client.get("/fees?token=USDC")
        self.assertEqual(response.json()["error"]["code"], "unsupported_token")

    @patch("app.gno.module_query")
    @patch("app.gno.network_status")
    def test_review_checks_deployed_signature_and_keeps_the_proposal(
        self, network_status, module_query
    ):
        import copy

        network_status.return_value = {"status": "connected", "source": "gno_indexer"}
        module_query.return_value = [{
            "FuncName": "Deposit",
            "Params": [{"Name": "cur", "Type": "interface { Previous() .uverse.realm }"}],
        }]
        proposal = {
            "request_id": "00000000-0000-0000-0000-000000000001",
            "network_id": "onyx-1",
            "sender": ADDRESS,
            "call": {
                "realm_path": "gno.land/r/gnoland/wugnot",
                "function": "Deposit",
                "args": [],
                "attached_coins": [{"denom": "ugnot", "amount": "1000"}],
            },
        }
        response = self.client.post("/api/v1/reviews", proposal, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["review_status"], "supported")
        self.assertEqual(response.json()["proposal"], proposal)
        module_query.assert_called_once_with("vm/qfuncs", "gno.land/r/gnoland/wugnot")

        unsupported = copy.deepcopy(proposal)
        unsupported["call"]["function"] = "Withdraw"
        response = self.client.post("/api/v1/reviews", unsupported, content_type="application/json")
        self.assertEqual(response.json()["review_status"], "unsupported")
        invalid = copy.deepcopy(proposal)
        invalid["call"]["attached_coins"][0]["amount"] = 1000
        response = self.client.post("/api/v1/reviews", invalid, content_type="application/json")
        self.assertEqual(response.status_code, 422)
        invalid["call"]["attached_coins"][0]["amount"] = "999"
        response = self.client.post("/api/v1/reviews", invalid, content_type="application/json")
        self.assertEqual(response.status_code, 422)
        module_query.assert_called_once()

        module_query.return_value = []
        response = self.client.post("/api/v1/reviews", proposal, content_type="application/json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["review_status"], "unavailable")

    @override_settings(GNO_REVIEW_CATALOG_REALM="gno.land/r/zetawallet/review_catalog")
    @patch("app.gno.module_query")
    def test_catalog_requires_matching_target_and_payment(self, module_query):
        from .reviews import DOCUMENTATION, deposit_catalog

        module_query.return_value = {
            "revision": "1",
            "entry": {
                "realm_path": "gno.land/r/gnoland/wugnot",
                "function": "Deposit",
                "arguments": [],
                "payment": {"denom": "ugnot", "required": True, "minimum": "1000"},
                "effect": "Wraps the attached native GNOT into wugnot.",
                "documentation": DOCUMENTATION,
            },
        }
        result = deposit_catalog()
        self.assertEqual(result["source"], "on_chain")
        self.assertEqual(result["revision"], "1")
        module_query.assert_called_once_with(
            "vm/qrender", "gno.land/r/zetawallet/review_catalog:deposit.json"
        )
        module_query.return_value["entry"]["payment"]["denom"] = "other"
        with self.assertRaises(DataUnavailable):
            deposit_catalog()
        module_query.return_value = {"error": "entry_not_found"}
        self.assertIsNone(deposit_catalog())


@override_settings(WALLET_DATA_MODE="live", GNO_NETWORK="onyx-1")
class BalanceFallbackTests(SimpleTestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    @patch("app.gno.module_query")
    def test_spendable_fallback_returns_total_holdings(self, query):
        query.side_effect = [
            DataUnavailable("Primary bank query unavailable"),
            {"coins": "100000000ugnot", "spendable": "90000000ugnot"},
        ]
        response = self.client.get(f"/wallet/{ADDRESS}/tokens")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["tokens"][0]["balance"], "100")
        self.assertEqual(response.json()["availability"]["balance"], "current")

    @patch("app.gno.balance")
    def test_tokens_and_portfolio_share_the_last_verified_snapshot(self, balance):
        balance.side_effect = [[{"symbol": "GNOT", "amount": "100"}], DataUnavailable("RPC down")]
        first = self.client.get(f"/wallet/{ADDRESS}/tokens").json()
        cached = self.client.get(f"/wallet/{ADDRESS}/portfolio")
        self.assertEqual(cached.status_code, 200)
        self.assertEqual(cached.json()["source"], "gno_rpc_cache")
        self.assertEqual(cached.json()["availability"]["balance"], "last_verified")
        self.assertEqual(cached.json()["balances"], [{"symbol": "GNOT", "amount": "100"}])
        self.assertEqual(cached.json()["balance_verified_at"], first["balance_verified_at"])

    @patch("app.gno.balance", side_effect=DataUnavailable("RPC down"))
    @patch("app.gno.transfers")
    def test_indexer_receipt_is_kept_separate_from_an_unknown_balance(self, transfers, balance):
        receipt = {
            "type": "receive",
            "status": "confirmed",
            "token": {"symbol": "GNOT", "amount": "100"},
        }
        transfers.return_value = ([receipt], {"type": "bank_transfers"})
        for endpoint in ("tokens", "portfolio"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(f"/wallet/{ADDRESS}/{endpoint}")
                payload = response.json()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(payload["availability"]["balance"], "unavailable")
                self.assertEqual(payload["indexed_activity"]["latest_incoming_transfer"], receipt)
                self.assertNotIn("balances", payload)
                self.assertNotIn("tokens", payload)
        transfers.assert_called_once_with(ADDRESS)

    @patch("app.gno.balance_activity")
    @patch("app.gno.module_query")
    def test_empty_bank_view_must_be_newer_than_indexed_receipt(self, query, activity):
        activity.return_value = {
            "source": "gno_indexer",
            "latest_incoming_transfer": {
                "timestamp": "2026-12-10T12:00:00.5Z",
                "token": {"symbol": "GNOT", "amount": "100"},
            },
        }
        receipt_time = int(datetime(2026, 12, 10, 12, tzinfo=timezone.utc).timestamp())
        for delta, expected in ((0, 503), (2, 200)):
            with self.subTest(delta=delta):
                query.side_effect = ["", {"coins": "", "block_time": str(receipt_time + delta)}]
                response = self.client.get(f"/wallet/{ADDRESS}/tokens")
                self.assertEqual(response.status_code, expected)
                if expected == 503:
                    self.assertNotIn("tokens", response.json())
                else:
                    self.assertEqual(response.json()["tokens"], [])
