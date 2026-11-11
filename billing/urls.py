from django.urls import path

from . import views

app_name = "billing"
urlpatterns = [
    path("lawyer/plan/", views.plan, name="plan"),
    path("lawyer/plan/checkout/", views.checkout, name="checkout"),
    path("lawyer/plan/manage/", views.portal, name="portal"),
    path("lawyer/plan/free/", views.downgrade, name="downgrade"),
    path("lawyer/plan/team/", views.team, name="team"),
    path("billing/stripe/webhook/", views.webhook, name="webhook"),
]
