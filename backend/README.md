# ZetaWallet backend

This Django API serves live Gno.land Onyx testnet data (`onyx-1`) by default. It uses the public RPC for bank balances and the transaction indexer for wallet activity. Mock mode is available for offline frontend development.

## Run locally

From the repository root, with Python 3.12+ and pip available:

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py runserver
```

Fetch a sample from the running server:

```bash
curl http://127.0.0.1:8000/wallet/g1manfred47kzduec920z88wfr64ylksmdcedlf5/tokens
```

For local frontend integration, set this in the Vite project's `.env.local` and restart Vite:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
```

The backend allows browser requests from `http://localhost:3000`, `http://localhost:5173`, and `https://zetawallet.vercel.app` by default. Set `ZETAWALLET_CORS_ORIGINS` to override the list. When the Chrome extension has an ID, add its exact `chrome-extension://<id>` origin to that list. The hosted frontend will need a separately deployed HTTPS API URL for shared access.

For deployment, set `ZETAWALLET_DEBUG=0`, `ZETAWALLET_SECRET_KEY`, and `ZETAWALLET_ALLOWED_HOSTS` (comma-separated hostnames). These endpoints require no database. If using another Gno network, configure `ZETAWALLET_GNO_NETWORK`, `ZETAWALLET_GNO_NETWORK_NAME`, `ZETAWALLET_GNO_PUBLIC_RPC_URL`, and `ZETAWALLET_GNO_INDEXER_URL` together. Set `ZETAWALLET_GNO_RPC_URL` separately for a server-only RPC URL. Only the public RPC setting is returned to clients.

## Live frontend contract

Use the connected wallet's lowercase Gno.land address. All four wallet routes accept `?network=gno` or `?network=onyx-1`. Omitting it selects the configured Gno network. Read `source` and `network` on successful wallet responses.

| Outcome | HTTP | Sample JSON |
| --- | --- | --- |
| Unsupported network, including `ethereum` | 400 | [Unsupported network](examples/live/unsupported-network.json) |
| Empty wallet balance | 200 | [Empty token list](examples/live/tokens-empty.json) |
| Invalid wallet address | 422 | [Invalid address](examples/live/invalid-address.json) |
| Wallet data provider failure | 503 | [Provider unavailable](examples/live/provider-unavailable.json) |
| Verified Onyx chain status | 200 | [RPC verified](examples/live/network.json), [indexer fallback](examples/live/network-indexer.json) |
| Onyx could not be verified | 503 | [Network unreachable](examples/live/network-unreachable.json) |

`GET /gno/network` returns `name`, `rpc`, `chainId`, `status`, and `latestBlock`. Parse its JSON on both HTTP 200 and 503. `source` identifies the verification source (`gno_rpc`, `gno_indexer`, or `null`). If the RPC status call fails, a matching indexer tip no more than 120 seconds old can verify the chain. In that case `rpcStatus` is `unverified`, so the frontend can show that the network is active while the signing RPC still needs verification by the wallet. `latestBlock` is an integer when connected and `null` when unreachable.

| GET route | Live coverage | Verified JSON sample |
| --- | --- | --- |
| `/wallet/{address}/tokens` | Bank balances as exact strings. Native GNOT has `decimals: 6`, a UI color, and a null contract. `contract` aliases `contract_address`. Logo is nullable and verification is omitted when unknown. Realm-issued tokens are outside current coverage. USD price, value, and change fields are nullable and currently return `null`. | [JSON](examples/live/tokens.json) |
| `/wallet/{address}/transactions` | Indexed sends and receives, newest first, up to 50 transactions from the latest 10,000 blocks. A transaction can produce multiple rows. Use hash, message index, and token symbol for row keys. Transactions include the block timestamp and transaction-level fee. Swap and pending coverage is unavailable. | [JSON](examples/live/transactions.json) |
| `/wallet/{address}/portfolio` | Current live bank balances. USD totals return `null`, and USD snapshot and chart arrays are empty. Use the `availability` fields to show that valuation data is unavailable. | [JSON](examples/live/portfolio.json) |
| `/wallet/{address}/alerts` | Failed outgoing bank transfers detected within the history window. Use `coverage` to distinguish this limited scan from unrestricted wallet monitoring. | [JSON](examples/live/alerts.json) |

A missing USD value should display as unavailable. In transactions and alerts, an empty list means the API found no matching entries within the reported coverage. The backend uses no wallet credentials or signing flow.

### Balance availability

Both `/tokens` and `/portfolio` try the Onyx bank balance query and fall back to the total holdings field of the bank spendable query. Interpret `availability.balance` as follows:

| HTTP | Balance state | Frontend handling |
| --- | --- | --- |
| 200 | `current` | Display the chain-reported total. The total can include locked funds. Let the wallet verify spendability before sending. |
| 200 | `last_verified` | Display the amount as last verified, with the UTC `balance_verified_at` timestamp. The backend retains a successful read for up to five minutes in its running process. |
| 503 | `unavailable` | Show balance unavailable and offer Retry. When present, `indexed_activity.latest_incoming_transfer` is a confirmed receipt for the activity view. Its amount does not establish current holdings. |

The existing `error.code: "wallet_data_unavailable"` is preserved on 503. The indexer exposes transaction history and supply, so it can confirm a receipt without supplying a wallet balance. A successful empty holdings list indicates the bank reported no holdings. If the indexer has a confirmed receipt, Django requires a bank view newer than that receipt before reporting empty holdings. The in-memory snapshot can be lost during a Render restart or cold start.

Network and RPC references are the [Gno.land network list](https://docs.gno.land/resources/gnoland-networks/) and [RPC documentation](https://docs.gno.land/resources/rpc-endpoints/).

## Offline mock examples

Start the server with `ZETAWALLET_DATA_MODE=mock python manage.py runserver` and use `DemoWallet01` as the address to reproduce these sample responses. Mock responses carry `source: "mock"` and showcase synthetic prices, chart points, and swaps.

| GET route | Sample JSON |
| --- | --- |
| `/wallet/{address}/tokens` | [tokens.json](examples/tokens.json) |
| `/wallet/{address}/transactions` | [transactions.json](examples/transactions.json) |
| `/wallet/{address}/portfolio` | [portfolio.json](examples/portfolio.json) |
| `/wallet/{address}/alerts` | [alerts.json](examples/alerts.json) |

- **Addresses.** The mock API accepts 1–128 ASCII letters or digits. Invalid path values return HTTP 422 with a JSON field error. Chain-specific validation depends on the target network.
- **Amounts and prices.** Balances, token amounts, gas fees, USD prices and values, and signed percentage changes are decimal strings. A native asset has a `null` contract address.
- **Transactions.** Entries are newest first. `type` is `send`, `receive`, or `swap`. On a swap, `token` is the amount sent and `received_token` is the amount received. `gas_fee` is the transaction fee in the network's asset and can be `null` when unavailable.
- **Portfolio.** `daily_snapshots` is the historical daily USD series. Both chart windows end on `as_of`, include that day, and run oldest to newest.
- **Alerts.** Severity is `low`, `medium`, or `high`. Related token and contract fields are nullable. Timestamps use UTC.

Run the local Phase 1 contract checks with `python manage.py test app` from `backend/`.

## Deploy staging on Render

The repository root contains [render.yaml](../render.yaml). It defines a free Python web service named `zetawallet-api` and sets its root directory to `backend`. Render generates the Django secret key and supplies the service hostname. The Blueprint enables live Onyx data and allows the local Vite and hosted Vercel frontend origins.

1. Commit and push the backend, including the root `render.yaml`, to the team repository.
2. In the [Render Dashboard](https://dashboard.render.com/), select **New > Blueprint**, connect the repository, and deploy the `zetawallet-api` service.
3. Copy the service's HTTPS base URL from Render. Use this URL for the checks below and for the frontend's `VITE_API_URL`.

Render probes `GET /health` for Django availability. `GET /gno/network` checks Onyx separately, so an RPC outage does not trigger an application restart.

```bash
API_URL=https://your-service.onrender.com
WALLET_ADDRESS=g1manfred47kzduec920z88wfr64ylksmdcedlf5
curl --fail-with-body "$API_URL/health"
curl --fail-with-body "$API_URL/gno/network"
for endpoint in tokens transactions portfolio alerts; do
  curl --fail-with-body -i -H 'Origin: https://zetawallet.vercel.app' \
    "$API_URL/wallet/$WALLET_ADDRESS/$endpoint?network=gno" || break
done
```

Verify HTTP 200 on each route, `chainId: "onyx-1"` and `status: "connected"` on the network route, and `Access-Control-Allow-Origin: https://zetawallet.vercel.app` on each wallet response. The first request after an idle period may take longer on Render Free.

## Phase 2 Onyx send and preflight API

All send reads accept `?network=gno` or `?network=onyx-1`. The connected wallet handles signing, broadcasting, and Receive QR display.

| Route | Behavior and sample JSON |
| --- | --- |
| `GET /fees?network=gno&token=GNOT` | Returns a GNOT minimum based on the chain's current gas price and a 2,000,000-gas simple transfer baseline. The fee is a decimal string in GNOT and `feeUsd` is null. This estimate is for native sends. Use the wallet's actual transaction fee and simulation for Realm calls. [JSON](examples/phase2/fee.json) |
| `GET /address/{address}/risk?network=gno` | Checks the address format and checksum. With no reputation source configured, valid addresses return `level: "review"` with the reason shown to the user. Invalid addresses return 422. [JSON](examples/phase2/address-risk.json) |
| `GET /tx/{hash}?network=gno` | Accepts 32-byte hex or standard Base64. Percent-encode Base64 path characters, or use the hex form from wallet history. Returns `success` or `failed` when indexed. HTTP 404 with `status: "unknown"` means no indexed result exists. Show pending in the frontend only when the wallet has acknowledged submission. [Success JSON](examples/phase2/transaction-status.json), [unknown JSON](examples/phase2/unknown-transaction.json) |
| `POST /api/v1/reviews` | Reviews one unsigned Onyx Realm action. Send a UUID `request_id`, `network_id: "onyx-1"`, `sender`, and a structured `call`. [Request](examples/phase2/review-request.json), [supported](examples/phase2/review.json), [unsupported](examples/phase2/unsupported-review.json) |

The first reviewed action is `gno.land/r/gnoland/wugnot` → `Deposit`. Pass `args: []` and exactly one `attached_coins` entry with `denom: "ugnot"` and an integer string of at least `"1000"` base units. The action wraps attached native GNOT into wugnot. The review references Gno's documentation and verifies the deployed function signature using `vm/qfuncs`. Without a deployed catalog configured, the review uses the backend's curated entry. The team-owned [catalog Realm source](../gno/review_catalog) and Django reader are included. Once the Realm is deployed on Onyx, set `ZETAWALLET_GNO_REVIEW_CATALOG_REALM` to its exact path. Django reads `vm/qrender` at `<realm>:deposit.json`, validates the action and payment fields, and returns its on-chain revision. A failure to verify a configured catalog returns 503.

Preflight returns the reviewed proposal for an exact frontend comparison. Require a fresh review after any change. Only prompt a wallet for a supported review and use the wallet to check chain, account, fee, and the proposed call. Unsupported actions return 200 with `review_status: "unsupported"`. A malformed proposal returns 422. A live verification failure returns 503 with `review_status: "unavailable"`. Execution, spendable balance, and actual fees remain unverified by preflight.

**Frontend retry behavior.** On HTTP 503 from `/fees`, show “Fee estimate unavailable” and offer Retry. On HTTP 503 from `/api/v1/reviews`, show “Review unavailable” and offer Retry. Keep **Continue to wallet** disabled until a fresh review returns `review_status: "supported"` for the current proposal. Preserve the entered fields while retrying.

See [Gno gas fees](https://docs.gno.land/resources/gas-fees/) and [the documented wugnot Deposit example](https://docs.gno.land/users/interact-with-gnokey/#call).

### Phase 2 wallet handoff

Use `VITE_API_URL=https://zetawallet-backend.onrender.com` and an Adena account on `onyx-1`. For the demo, use faucet funds and a second test address you control.

1. Submit a small native send in Adena, using `/address/{address}/risk` and `/fees` to populate the review screen. Treat a 503 as unavailable. Use Adena's proposed fee for the actual transaction.
2. Poll `/tx/{hash}?network=gno` with the hash from the wallet until the status is `success` or `failed`. Start pending after Adena acknowledges submission. While pending, a 404 with `unknown` means the indexer has no result yet. Refresh both affected wallets after confirmation.
3. Load [review-request.json](examples/phase2/review-request.json), replace the sender with the connected address, use a fresh UUID, and review the proposal. Send the unchanged proposal to Adena after user approval. Confirm the resulting hash through `/tx/{hash}`.
4. Demonstrate that changing the amount or target requires a new review and that an unsupported, invalid, or unavailable review cannot continue to signing.
5. Record the hashes, the UI outcome, and the catalog source and revision if the [team Realm](../gno/review_catalog/README.md) has been configured.

Onyx faucet and explorer links are listed in the [Onyx endpoint registry](https://gno.land/r/moul/zones/v0:zone/onyx).

## Phase 3 AI chat and Realm discovery

### POST /ai/chat

Send `Content-Type: application/json`. The request takes `message` (up to 2,000 characters), optional `history` (up to 10 `user` or `assistant` messages with `text` up to 600 characters each), and optional `context` containing a public `walletAddress`, `network` (`gno` or `onyx-1`), and `tokenBalances`. The server verifies the address and reads wallet facts from its own sources. Client balances are ignored. Avoid sending any secrets in chat text or wallet context.

Successful responses contain `text` and optionally `card` (`title` and `rows` of `label` and `value`), `actions`, and `followUps`. Render `text` as Markdown with raw HTML disabled and safe links. Display action buttons only for `OPEN_SEND`, `OPEN_ASSETS`, `OPEN_TRANSACTIONS`, `OPEN_APPROVALS`, and `OPEN_LEARN`. `OPEN_SEND` can prefill a native GNOT amount for a simple direct command. Every action only navigates. The endpoint returns one JSON response and does not stream.

- [Request](examples/phase3/chat-request.json)
- [Transaction response](examples/phase3/chat-transaction.json)
- [Knowledge response](examples/phase3/chat-learn.json)
- [Send navigation](examples/phase3/chat-navigation.json)

Typical questions include wallet balances, the latest indexed bank transfer, gas fees, smart contracts, Gno.land, and DeFi. The knowledge base searches curated summaries from official Gno and Ethereum documentation. Wallet answers use the server's public RPC or indexer. The indexer window may omit older transfers, swaps, and Realm calls.

For model-generated answers, set `OPENROUTER_API_KEY` in Render Environment for this service. The default model is `meta/muse-ember-1.1:free`, with OpenRouter selecting an available provider. Override the model with `ZETAWALLET_OPENROUTER_MODEL` or the provider with `ZETAWALLET_OPENROUTER_PROVIDER`. An explicitly empty provider lets OpenRouter choose the route. OpenRouter receives validated conversation text and selected reference summaries, without the structured wallet context. Common credential patterns are rejected. Wallet-specific reads and navigation are handled by Django. Without the key, Django still answers supported wallet and knowledge questions and greetings. It keeps no server-side chat history.

| HTTP | Handling |
| --- | --- |
| 400, 413, 415, 422 | Correct the payload, size, content type or fields. |
| 429 | Disable submission until the `Retry-After` duration has passed. |
| 502 | Show that the model provider is unavailable and allow retry. |
| 500 | Show a generic chat error and allow retry. |

The in-memory defaults are 12 valid chat requests per remote address per minute and 100 model calls per UTC day per running process. Configure `ZETAWALLET_CHAT_REQUESTS_PER_MINUTE` and `ZETAWALLET_CHAT_PROVIDER_REQUESTS_PER_DAY` as needed. A reverse proxy can group multiple users under one address. Set a key-level spending limit in OpenRouter for a cap that survives restarts. Verified per-account limits require an authenticated account.

### GET /gno/realms?network=gno

Returns a curated directory beginning with Wrapped GNOT. Each entry has `path`, `name`, `description`, `verified`, `functions`, and `calls24h`. The configured team catalog is added when available. `verified` means the deployed functions were read through RPC. Display an unknown count when `calls24h` is null. A number counts indexed calls in the 24-hour window ending at `callsAsOf`. The backend leaves the count unavailable when it cannot establish the window or the query reaches its cap. [Sample JSON](examples/phase3/realms.json)

## Phase 4 wallet activity, assets, and approvals

These routes accept `?network=gno` or `?network=onyx-1`.

| Route | Behavior |
| --- | --- |
| `GET /wallet/{address}/notifications` | Derives rows from the existing indexed bank-transfer window. Use `id` to deduplicate polling results and store read state locally. The backend returns `read: false` on every response. `transactionHash` can link the item to transaction details. [Mock JSON](examples/phase4/notifications-mock.json) |
| `GET /wallet/{address}/security-activity` | Returns `security_activity` rows with `id`, `text`, and `time`. Live entries are derived from failed outgoing bank transfers and use **Review advised** wording. [Mock JSON](examples/phase4/security-activity-mock.json) |
| `GET /wallet/{address}/approvals` | Discovers direct `wugnot.Approve` calls in the latest 50,000 indexed blocks, then reads those spenders' current on-chain allowances. Returns up to eight candidate spenders from the newest 25 matching transactions. A zero allowance is removed from the active list. [Illustrative JSON](examples/phase4/approvals-example.json) |
| `GET /wallet/{address}/tokens?include=grc20` | Adds Wrapped GNOT when its live `BalanceOf` is positive. Inspect `availability.wugnot`. `unavailable` means the Realm lookup failed, and the native holdings can still be shown. [Illustrative JSON](examples/phase4/wrapped-token-example.json) |

A live notification represents an indexed event. Pending is available in mock mode for UI development and can also be tracked from the wallet's local submission state. An empty notification or activity list applies to the response's `coverage` window. HTTP 503 means an upstream read could not be verified and the screen should offer Retry.

The approval list covers recent direct Wrapped GNOT approvals. Older grants, other tokens, and nested calls are outside that coverage. `tokenContract` is a Realm path, and `spender` is its exact Gno address. `amount` is an exact integer string in the deployed token’s units. The Onyx wugnot contract declares `decimals: 0`; one wugnot unit wraps one ugnot. Approval spender names and last usage are unavailable, and `verified: false` refers to the spender identity. The wallet owns revoke signing. After a confirmed revoke, refetch the endpoint. If the RPC view is behind the indexer or conflicts with the latest revoke, Django returns 503 and preserves uncertainty.

Portfolio USD valuation and chart history still require a verified price source and persistent snapshots. The Phase 4 examples labelled illustrative are contract examples generated with controlled values.
