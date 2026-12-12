from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .gno import DataUnavailable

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
