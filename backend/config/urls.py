from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("accounts/", include("accounts.urls")),
    path("app/", include("cases.urls")),
    path("", include("billing.urls")),
    path("lawyer/", include("lawyers.urls")),
    path("console/", include("console.urls")),
    path("notifications/", include("notifications.urls")),
    path("", include("agents.urls")),
]

handler404 = "core.views.not_found"
