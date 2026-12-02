from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.landing, name="landing"),
    path("home/", views.home, name="home"),
    path("privacy/", views.privacy_notice, name="privacy_notice"),
    path("help/", views.help_page, name="help"),
    path("help/ask/", views.help_ask, name="help_ask"),
]
