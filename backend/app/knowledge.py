import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    terms: frozenset[str]
    summary: str


ARTICLES = (
    Article("Gno gas fees", "https://docs.gno.land/resources/gas-fees/",
            frozenset("gas fee fees ugnot simulation".split()),
            "Gno transactions declare a gas limit and a flat fee in ugnot. The network checks the fee "
            "against its current minimum gas price. Wallet simulation can estimate the gas needed for the exact call."),
    Article("Gno networks", "https://docs.gno.land/resources/gnoland-networks/",
            frozenset("onyx testnet network chain gno gnot".split()),
            "Onyx is the Gno.land testnet with chain ID onyx-1. Testnet GNOT is used to try transfers and Realm calls."),
    Article("Working with Gno Realms", "https://docs.gno.land/resources/realms/",
            frozenset("contract contracts smart realm realms gno".split()),
            "A Realm is a Gno package with on-chain state. Calling an exported function in a transaction "
            "can change that state. Read-only queries can inspect exposed data without submitting a transaction."),
    Article("Using an external wallet", "https://docs.gno.land/users/third-party-wallets/",
            frozenset("wallet wallets adena key keys seed signing sign connect".split()),
            "A connected wallet manages the signing keys and displays transactions for approval. "
            "Only enter recovery information in the wallet's own trusted recovery flow."),
    Article("Gno transaction types", "https://docs.gno.land/users/interact-with-gnokey/",
            frozenset("transaction transactions transfer transfers send receive deposit wugnot".split()),
            "A bank send moves native coins. A Realm call can attach coins. The documented wugnot Deposit "
            "call wraps attached GNOT into wugnot."),
    Article("Decentralized finance", "https://ethereum.org/en/defi/",
            frozenset("defi decentralised decentralized liquidity lending swap swaps dex".split()),
            "DeFi uses blockchain applications for activities such as trading and lending. Liquidity, "
            "contract behavior, and market conditions affect outcomes."),
)


def search(message):
    words = set(re.findall(r"[a-z]+", message.lower()))
    ranked = sorted(ARTICLES, key=lambda article: len(article.terms & words), reverse=True)
    return [article for article in ranked if article.terms & words][:3]
