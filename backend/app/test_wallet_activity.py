import base64
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from . import gno, grc20
from .tests import ADDRESS

SPENDER = "g1t8yrksdm32y64qltyfsccj4xxw53dm7elmvwdh"
COVERAGE = {"from_block": 10, "through_block": 100}


@override_settings(WALLET_DATA_MODE="live")
class WalletActivityTests(SimpleTestCase):
    @patch("app.gno.transfers")
    def test_same_activity_has_stable_notification_id_and_security_alert(self, transfers):
        transfers.return_value = ([{
            "hash": "ABCD", "message_index": 1, "type": "send", "status": "failed",
            "token": {"symbol": "GNOT", "amount": "1"},
            "timestamp": "2026-12-13T12:00:00Z",
        }], COVERAGE)
        url = f"/wallet/{ADDRESS}/notifications?network=gno"
        first = self.client.get(url).json()["notifications"][0]
        self.assertEqual(first, self.client.get(url).json()["notifications"][0])
        self.assertEqual(first["id"], "ABCD:1:GNOT")
        self.assertFalse(first["read"])
        security = self.client.get(f"/wallet/{ADDRESS}/security-activity").json()
        self.assertTrue(security["security_activity"][0]["text"].startswith("Review advised."))

    @patch("app.gno.transfers", side_effect=gno.DataUnavailable("indexer unavailable"))
    def test_outage_does_not_become_empty_activity(self, transfers):
        response = self.client.get(f"/wallet/{ADDRESS}/notifications")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("notifications", response.json())

    @patch("app.gno.tokens")
    @patch("app.grc20.realm_amount", side_effect=gno.DataUnavailable("RPC offline"))
    def test_optional_wrapped_balance_preserves_native_tokens_on_rpc_error(self, query, tokens):
        tokens.return_value = {"tokens": [{"symbol": "GNOT", "balance": "12"}], "availability": {}}
        response = self.client.get(f"/wallet/{ADDRESS}/tokens?include=grc20")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["availability"]["wugnot"], "unavailable")
        self.assertEqual(response.json()["tokens"], [{"symbol": "GNOT", "balance": "12"}])

    @patch("app.gno.module_query")
    def test_amount_decodes_verified_integer_and_amino_zero(self, query):
        value = {"T": {"@type": "/gno.PrimitiveType", "value": "1024"}}
        query.return_value = {"results": [value]}
        self.assertEqual(grc20.realm_amount("BalanceOf", ADDRESS), 0)
        value["N"] = base64.b64encode((1_234_567).to_bytes(8, "little")).decode()
        self.assertEqual(grc20.realm_amount("BalanceOf", ADDRESS), 1_234_567)

    @patch("app.gno.block_times", return_value={77: "2026-12-13T12:00:00Z"})
    @patch("app.grc20.verify_approval_rpc")
    @patch("app.grc20.discover_spenders")
    @patch("app.grc20.realm_amount")
    def test_refetch_reads_rpc_allowance_after_revoke(self, allowance, discover, verify, times):
        discover.return_value = ([(SPENDER, (77, 1_000_000))], COVERAGE)
        allowance.side_effect = [1_000_000, 0]
        path = f"/wallet/{ADDRESS}/approvals"
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        item = response.json()["approvals"][0]
        self.assertEqual(item["amount"], "1000000")
        self.assertEqual(item["spender"], SPENDER)
        self.assertEqual(item["tokenContract"], "gno.land/r/gnoland/wugnot")
        self.assertEqual(self.client.get(path).json()["approvals"], [])

    @patch("app.grc20.verify_approval_rpc", side_effect=gno.DataUnavailable("stale RPC"))
    @patch("app.grc20.discover_spenders")
    def test_approval_lookup_fails_closed_when_the_rpc_is_behind(self, discover, verify):
        discover.return_value = ([(SPENDER, (101, 0))], COVERAGE)
        response = self.client.get(f"/wallet/{ADDRESS}/approvals")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("approvals", response.json())

    @patch("app.grc20.realm_amount", return_value=1234567)
    def test_wrapped_gnot_metadata_preserves_zero_decimal_contract_units(self, amount):
        result = grc20.add_wrapped_balance({"tokens": [], "availability": {}}, ADDRESS)
        token = result["tokens"][0]
        self.assertEqual(token["decimals"], 0)
        self.assertEqual(token["balance"], "1234567")
