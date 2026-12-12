from django.urls import path

from app import views

urlpatterns = [
    path("health", views.health, name="health"),
    path("gno/network", views.network_status, name="gno-network"),
    path("wallet/<str:address>/tokens", views.tokens, name="wallet-tokens"),
    path("wallet/<str:address>/transactions", views.transactions, name="wallet-transactions"),
    path("wallet/<str:address>/portfolio", views.portfolio, name="wallet-portfolio"),
    path("wallet/<str:address>/alerts", views.alerts, name="wallet-alerts"),
]
