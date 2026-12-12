# ZetaWallet Onyx review catalog

This Realm publishes revision 1 of the `wugnot.Deposit` entry. It publishes the target, function, user arguments, ugnot payment rule, documented effect, and source. The deployer is the maintainer and can register or disable this predefined entry with `SetDepositEnabled`. Changing availability increments the published revision. Catalog metadata for the supported action is fixed in this package; publish a new versioned Realm path to change the action schema.

## Deploy with the team wallet

1. Use the team’s funded Onyx deployer. Its public address gives it an address-based namespace at `gno.land/r/<g1-address>/review_catalog`. Set `module` in `gnomod.toml` to that path and use the same path for deployment and Django configuration.
2. Run `gno test .` in this directory. Deploy to Onyx with the team's funded wallet on chain `onyx-1`. Use the Gno toolchain's simulation to choose the gas and storage-deposit limits. The team wallet handles signing and approval. [Deploy a Realm on testnet](https://docs.gno.land/builders/getting-started/)
3. Read the published entry and verify revision `1` and the expected payment rule.

```bash
gnokey query vm/qrender \
  -remote https://rpc.onyx.testnets.gno.land:443 \
  -data 'gno.land/r/YOUR_NAMESPACE/review_catalog:deposit.json'
```

4. Set `ZETAWALLET_GNO_REVIEW_CATALOG_REALM` on Render to the exact deployed path without the `:deposit.json` suffix.
5. Submit the [sample proposal](../../backend/examples/phase2/review-request.json) to the hosted `POST /api/v1/reviews`. Check for HTTP 200, `review_status: "supported"`, and `catalog.source: "on_chain"` with the deployed Realm path and revision.


### Simulate the deployment

From `gno/review_catalog`, set these variables to the path you placed in `gnomod.toml` and the local wallet key name:

```bash
CATALOG_REALM='gno.land/r/<g1-address>/review_catalog'
SIGNER='your-onyx-key-name'
RPC='https://rpc.onyx.testnets.gno.land:443'

gnokey maketx addpkg \
  -pkgpath "$CATALOG_REALM" -pkgdir . \
  -chainid onyx-1 -remote "$RPC" \
  -gas-wanted 5000000 -gas-fee 5000ugnot \
  -simulate only "$SIGNER"
```

Use the simulation output to choose the gas and storage-deposit limits. To publish, run the reviewed command with those limits and replace `-simulate only` with `-simulate test -broadcast=true`. Capture the deployment hash and run the readback above before configuring Render. The deployer becomes the maintainer. [Gas simulation and fee guidance](https://docs.gno.land/resources/gas-fees/)
