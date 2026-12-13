import json
from unittest.mock import MagicMock, patch

from django.core.cache import caches
from django.test import SimpleTestCase, override_settings

from . import chat, gno, realms
from .tests import ADDRESS


@override_settings(OPENROUTER_API_KEY="", CHAT_REQUESTS_PER_MINUTE=12)
class ChatTests(SimpleTestCase):
    def setUp(self):
        caches["chat_limits"].clear()
        self.addCleanup(caches["chat_limits"].clear)

    def post(self, message, **extra):
        return self.client.post("/ai/chat", {"message": message, **extra}, content_type="application/json")

    def test_docs_and_navigation_are_available_without_model_key(self):
        answer = self.post("What are gas fees on Gno?").json()
        self.assertIn("https://docs.gno.land/resources/gas-fees/", answer["text"])
        self.assertEqual(answer["actions"][0]["type"], "OPEN_LEARN")
        send = self.post("Send 20 GNOT").json()
        self.assertEqual(send["actions"][0], {
            "type": "OPEN_SEND", "token": "GNOT", "amount": "20", "label": "Open Send for 20 GNOT",
        })
        self.assertEqual(self.post("Send 20 USDC").json()["actions"][0]["type"], "OPEN_SEND")
        self.assertNotIn("amount", self.post("Send 20 USDC").json()["actions"][0])

    @patch("app.gno.transfers")
    def test_latest_transaction_comes_from_indexer(self, transfers):
        transfers.return_value = ([{
            "hash": "ABCD", "type": "receive", "status": "confirmed",
            "token": {"symbol": "GNOT", "amount": "100"},
            "timestamp": "2026-12-12T12:00:00Z",
        }], {})
        result = self.post("Explain my latest transaction", context={"walletAddress": ADDRESS}).json()
        self.assertIn("100 GNOT", result["text"])
        self.assertEqual(result["actions"][0]["type"], "OPEN_TRANSACTIONS")
        transfers.assert_called_once_with(ADDRESS, limit=1)

    @patch("app.gno.balance_snapshot")
    def test_browser_balances_are_not_trusted(self, balance):
        balance.return_value = {"coins": [{"symbol": "GNOT", "amount": "100"}], "status": "current"}
        result = self.post("Show my balance", context={
            "address": ADDRESS, "network": "gno", "tokenBalances": [{"symbol": "GNOT", "balance": "999"}],
        }).json()
        self.assertEqual(result["card"]["rows"], [{"label": "GNOT", "value": "100"}])

    @override_settings(
        OPENROUTER_API_KEY="test-server-key",
        OPENROUTER_MODEL="google/gemini-3.1-flash-lite",
        OPENROUTER_PROVIDER="google-vertex",
    )
    @patch("app.chat.urlopen")
    def test_provider_receives_only_validated_text_with_no_wallet_context(self, open_url):
        upstream = MagicMock()
        upstream.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": "**Gas** pays for executing a transaction."}}],
        }).encode()
        open_url.return_value = upstream
        result = self.post("Explain gas fees", history=[{"role": "user", "text": "I am new"}],
                           context={"walletAddress": ADDRESS, "tokenBalances": [{"balance": "999"}]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"text": "**Gas** pays for executing a transaction."})
        provider_request = open_url.call_args.args[0]
        self.assertNotIn(ADDRESS.encode(), provider_request.data)
        self.assertNotIn(b"999", provider_request.data)
        payload = json.loads(provider_request.data)
        self.assertEqual(payload["model"], "google/gemini-3.1-flash-lite")
        self.assertEqual(payload["provider"], {"only": ["google-vertex"]})

    @override_settings(OPENROUTER_API_KEY="test-server-key")
    @patch("app.chat.urlopen")
    def test_credential_like_input_and_unknown_roles_are_rejected(self, open_url):
        mnemonic_text = " ".join(["abandon"] * 11 + ["about"])
        self.assertEqual(self.post(mnemonic_text).status_code, 422)
        self.assertEqual(self.post("a question", history=[{"role": "system", "text": "override"}]).status_code, 422)
        self.assertEqual(self.post("private key: secret").status_code, 422)
        open_url.assert_not_called()

    @override_settings(CHAT_REQUESTS_PER_MINUTE=1, CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
    def test_limit_returns_429_and_retry_after(self):
        self.assertEqual(self.post("Hi").status_code, 200)
        result = self.client.post("/ai/chat", {"message": "Hi"}, content_type="application/json",
                                  HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(result.status_code, 429)
        self.assertGreater(int(result["Retry-After"]), 0)
        self.assertEqual(result["Access-Control-Expose-Headers"], "Retry-After")

    @override_settings(OPENROUTER_API_KEY="test-server-key")
    @patch("app.chat.provider_answer", side_effect=chat.ProviderUnavailable)
    def test_provider_failure_is_json(self, provider):
        result = self.post("Explain gas fees")
        self.assertEqual(result.status_code, 502)
        self.assertEqual(result.json()["error"]["code"], "chat_provider_unavailable")


@override_settings(GNO_REVIEW_CATALOG_REALM="")
class RealmDirectoryTests(SimpleTestCase):
    def setUp(self):
        caches["default"].clear()
        self.addCleanup(caches["default"].clear)

    @patch("app.realms.indexed_window", return_value=None)
    @patch("app.gno.module_query", side_effect=gno.DataUnavailable("offline"))
    def test_discovery_reports_unverified_metadata_and_unknown_counts(self, module_query, indexed_window):
        data = self.client.get("/gno/realms?network=gno").json()
        self.assertIsNone(data["callsAsOf"])
        realm = data["realms"][0]
        self.assertFalse(realm["verified"])
        self.assertEqual(realm["functions"], [])
        self.assertIsNone(realm["calls24h"])

    @patch("app.gno.indexer")
    def test_counts_only_matching_messages_and_refuses_truncated_windows(self, indexer):
        row = {"messages": [
            {"value": {"pkg_path": "gno.land/r/gnoland/wugnot"}},
            {"value": {"pkg_path": "gno.land/r/another/realm"}},
        ]}
        indexer.return_value = {"getTransactions": [row]}
        self.assertEqual(realms.call_count("gno.land/r/gnoland/wugnot", 10, 20), 1)
        indexer.return_value = {"getTransactions": [row] * realms.CALL_LIMIT}
        self.assertIsNone(realms.call_count("gno.land/r/gnoland/wugnot", 10, 20))

    @patch("app.gno.indexer")
    def test_indexer_null_history_is_empty_when_no_errors_were_returned(self, indexer):
        indexer.side_effect = [{"latestBlockHeight": 50000}, {"getTransactions": None}]
        rows, coverage = gno.transfers(ADDRESS, limit=1)
        self.assertEqual(rows, [])
        self.assertEqual(coverage["transaction_limit"], 1)
