from django.urls import path

from . import views

app_name = "lawyers"
urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("profile/", views.profile, name="profile"),
    path("verification/", views.verification, name="verification"),
    path("cases/<uuid:case_id>/", views.case_file, name="case"),
    path("cases/<uuid:case_id>/decide/", views.decide, name="decide"),
    path("cases/<uuid:case_id>/conflict-check/", views.clear_conflict, name="clear_conflict"),
    path("cases/<uuid:case_id>/close/", views.close, name="close"),
    path("requests/<int:mandate_id>/interest/", views.interest, name="interest"),
    path("cases/<uuid:case_id>/export/", views.export, name="export"),
    path("cases/<uuid:case_id>/messages/", views.send, name="send"),
    path("cases/<uuid:case_id>/messages/list/", views.messages_partial, name="messages_partial"),
    path("cases/<uuid:case_id>/documents/<uuid:evidence_id>/download/", views.download, name="download"),
]
