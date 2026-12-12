import re

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_safe

from . import fixtures, gno

WALLET_ADDRESS = re.compile(r"[A-Za-z0-9]{1,128}")


def wallet_response(request, address, endpoint):
    network = request.GET.get("network", "gno")
    if network not in {"gno", settings.GNO_NETWORK}:
        return JsonResponse(
            {"error": {
                "code": "unsupported_network",
                "message": "This API supports the configured Gno.land network.",
                "supportedNetworks": ["gno"],
            }},
            status=400,
        )
    mock = settings.WALLET_DATA_MODE == "mock"
    valid = WALLET_ADDRESS.fullmatch(address) if mock else gno.valid_address(address)
    if not valid:
        return JsonResponse(
            {
                "detail": [
                    {
                        "loc": ["path", "address"],
                        "msg": (
                            "Use 1–128 ASCII letters or digits."
                            if mock else "Use a valid lowercase Gno.land wallet address."
                        ),
                        "type": "invalid_address",
                    }
                ]
            },
            status=422,
        )
    if mock:
        return JsonResponse(getattr(fixtures, endpoint)(address))
    if settings.WALLET_DATA_MODE != "live":
        return JsonResponse({"error": {"code": "wallet_data_not_configured"}}, status=503)
    try:
        return JsonResponse(getattr(gno, endpoint)(address))
    except gno.DataUnavailable as exc:
        response = gno.wallet_response(address, "unavailable")
        response["error"] = {"code": "wallet_data_unavailable", "message": str(exc)}
        return JsonResponse(response, status=503)


@require_GET
def tokens(request, address):
    return wallet_response(request, address, "tokens")


@require_GET
def transactions(request, address):
    return wallet_response(request, address, "transactions")


@require_GET
def portfolio(request, address):
    return wallet_response(request, address, "portfolio")


@require_GET
def alerts(request, address):
    return wallet_response(request, address, "alerts")


@require_GET
def network_status(request):
    response = gno.network_status()
    return JsonResponse(
        response, status=200 if response["status"] == "connected" else 503
    )



@require_safe
def health(request):
    return JsonResponse({"status": "ok"})
