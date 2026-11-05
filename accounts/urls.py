from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("sign-in/", views.sign_in, name="sign_in"),
    path("register/", views.register, name="register"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("sign-in/verify/", views.verify, name="verify"),
    path("security/", views.security, name="security"),
    path("set-password/<str:uidb64>/<str:token>/", views.set_password, name="set_password"),
]
