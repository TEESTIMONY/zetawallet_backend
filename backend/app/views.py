import json
import logging
import re

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_safe

from . import chat, fixtures, gno, grc20, realms, reviews, send, wallet_activity

logger = logging.getLogger(__name__)
WALLET_ADDRESS = re.compile(r"[A-Za-z0-9]{1,128}")


def unsupported_network(request):
    if request.GET.get("network", "gno") in {"gno", settings.GNO_NETWORK}:
        return None
    return api_error(
        "unsupported_network",
        "This API supports the configured Gno.land network.",
        status=400,
        supportedNetworks=["gno"],
    )


def api_error(code, message, status, **details):
    return JsonResponse({"error": {"code": code, "message": message, **details}}, status=status)


def wallet_response(request, address, endpoint):
    network_error = unsupported_network(request)
    if network_error is not None:
        return network_error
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
    activity_views = {
        "notifications": wallet_activity.notifications,
        "security_activity": wallet_activity.security_activity,
    }
    activity_view = activity_views.get(endpoint)
    if mock and endpoint == "approvals":
        return JsonResponse({"address": address, "source": "mock", "approvals": []})
    if mock and activity_view is None:
        return JsonResponse(getattr(fixtures, endpoint)(address))
    if not mock and settings.WALLET_DATA_MODE != "live":
        return JsonResponse({"error": {"code": "wallet_data_not_configured"}}, status=503)
    try:
        if activity_view is not None:
            return JsonResponse(activity_view(address, mock=mock))
        if endpoint == "approvals":
            return JsonResponse(grc20.approvals(address))
        result = getattr(gno, endpoint)(address)
        if endpoint == "tokens" and request.GET.get("include") == "grc20":
            grc20.add_wrapped_balance(result, address)
        return JsonResponse(result)
    except gno.DataUnavailable as exc:
        response = gno.wallet_response(address, "unavailable")
        response["error"] = {"code": "wallet_data_unavailable", "message": str(exc)}
        if endpoint in {"tokens", "portfolio"}:
            response["availability"] = {"balance": "unavailable"}
            activity = gno.balance_activity(address)
            if activity is not None:
                response["indexed_activity"] = activity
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


@require_GET
def fee_estimate(request):
    network_error = unsupported_network(request)
    if network_error is not None:
        return network_error
    if request.GET.get("token", "GNOT") != "GNOT":
        return api_error("unsupported_token", "Only native GNOT transfers are supported.", 400)
    try:
        return JsonResponse(send.fee_estimate())
    except gno.DataUnavailable as exc:
        return api_error("fee_unavailable", str(exc), 503)


@require_GET
def address_risk(request, address):
    network_error = unsupported_network(request)
    if network_error is not None:
        return network_error
    if not gno.valid_address(address):
        return api_error("invalid_address", "Use a valid lowercase Gno.land wallet address.", 422)
    return JsonResponse({
        "address": address,
        "network": settings.GNO_NETWORK,
        "level": "review",
        "reason": "Review advised. Address format is valid, but reputation data is unavailable.",
        "checks": {"addressFormat": "passed", "reputation": "unavailable"},
    })


@require_GET
def transaction_status(request, tx_hash):
    network_error = unsupported_network(request)
    if network_error is not None:
        return network_error
    digest = send.normalize_hash(tx_hash)
    if digest is None:
        return api_error("invalid_hash", "Use a 32-byte transaction hash in hex or base64.", 422)
    try:
        result = send.transaction_status(digest)
    except gno.DataUnavailable as exc:
        return api_error("transaction_status_unavailable", str(exc), 503)
    return JsonResponse(result, status=404 if result["status"] == "unknown" else 200)


@csrf_exempt
@require_POST
def create_review(request):
    # Public stateless analysis of an unsigned proposal.
    if request.content_type != "application/json":
        return api_error("unsupported_media_type", "Use application/json.", 415)
    body = request.read(8193)
    if len(body) > 8192:
        return api_error("request_too_large", "Limit proposal JSON to 8 KB.", 413)
    try:
        proposal = json.loads(body)
    except (ValueError, RecursionError):
        return api_error("invalid_json", "Provide a valid JSON object.", 400)
    try:
        result, status = reviews.review(proposal)
    except reviews.InvalidProposal as exc:
        return api_error("invalid_request", str(exc), 422)
    return JsonResponse(result, status=status)


@csrf_exempt
@require_POST
def ai_chat(request):
    if request.content_type != "application/json":
        return api_error("unsupported_media_type", "Use application/json.", 415)
    body = request.read(16_385)
    if len(body) > 16_384:
        return api_error("request_too_large", "Limit chat JSON to 16 KB.", 413)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return api_error("invalid_json", "Provide a valid JSON object.", 400)
    try:
        message, history, address = chat.validate(data)
        return JsonResponse(chat.answer(message, history, address, request.META.get("REMOTE_ADDR") or "unknown"))
    except chat.InvalidChat as exc:
        return api_error("invalid_chat", str(exc), 422)
    except chat.QuotaExceeded as exc:
        result = api_error("chat_rate_limited", "Chat limit reached. Try again later.", 429)
        result["Retry-After"] = str(exc.retry_after)
        return result
    except chat.ProviderUnavailable as exc:
        logger.warning("Chat provider unavailable (%s)", exc.reason)
        return api_error(
            "chat_provider_unavailable",
            "The chat provider is unavailable. Retry shortly.",
            502,
            reason=exc.reason,
            model=settings.OPENROUTER_MODEL,
        )
    except Exception as exc:
        logger.error("Chat processing failed (%s)", type(exc).__name__)
        return api_error("chat_failed", "Could not process this chat request.", 500)


@require_GET
def realm_directory(request):
    network_error = unsupported_network(request)
    if network_error is not None:
        return network_error
    return JsonResponse(realms.directory())


@require_GET
def notifications(request, address):
    return wallet_response(request, address, "notifications")


@require_GET
def security_activity(request, address):
    return wallet_response(request, address, "security_activity")


@require_GET
def approvals(request, address):
    return wallet_response(request, address, "approvals")
