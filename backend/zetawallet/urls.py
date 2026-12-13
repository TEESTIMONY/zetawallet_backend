from django.urls import path

from app import views

urlpatterns = [
    path("wallet/<str:address>/approvals", views.approvals, name="wallet-approvals"),
    path("wallet/<str:address>/notifications", views.notifications, name="wallet-notifications"),
    path("wallet/<str:address>/security-activity", views.security_activity, name="wallet-security-activity"),
    path("ai/chat", views.ai_chat, name="ai-chat"),
    path("gno/realms", views.realm_directory, name="gno-realms"),
    path("api/v1/reviews", views.create_review, name="create-review"),
    path("fees", views.fee_estimate, name="fee-estimate"),
    path("address/<str:address>/risk", views.address_risk, name="address-risk"),
    path("tx/<path:tx_hash>", views.transaction_status, name="transaction-status"),
    path("health", views.health, name="health"),
    path("gno/network", views.network_status, name="gno-network"),
    path("wallet/<str:address>/tokens", views.tokens, name="wallet-tokens"),
    path("wallet/<str:address>/transactions", views.transactions, name="wallet-transactions"),
    path("wallet/<str:address>/portfolio", views.portfolio, name="wallet-portfolio"),
    path("wallet/<str:address>/alerts", views.alerts, name="wallet-alerts"),
]
