from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("sign-in/", views.sign_in, name="sign_in"),
    path("register/", views.register, name="register"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("sign-in/verify/", views.verify, name="verify"),
    path("security/", views.security, name="security"),
    path("linkedin/", views.linkedin_start, name="linkedin_start"),
    path("linkedin/callback/", views.linkedin_callback, name="linkedin_callback"),
    path("linkedin/confirm/", views.linkedin_confirm, name="linkedin_confirm"),
    path("linkedin/disconnect/", views.linkedin_disconnect, name="linkedin_disconnect"),
    path("set-password/<str:uidb64>/<str:token>/", views.set_password, name="set_password"),
]
