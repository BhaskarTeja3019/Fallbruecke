from django.urls import path

from . import views, voice_views

app_name = "cases"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("cases/new/", views.new_case, name="new"),
    path("voice/transcribe/", voice_views.transcribe, name="voice_transcribe"),
    path("voice/browser-consent/", voice_views.browser_consent, name="voice_browser_consent"),
    path("cases/<uuid:case_id>/", views.overview, name="overview"),
    path("cases/<uuid:case_id>/facts/", views.facts, name="facts"),
    path("cases/<uuid:case_id>/type/", views.choose_type, name="choose_type"),
    path("cases/<uuid:case_id>/documents/", views.documents, name="documents"),
    path("cases/<uuid:case_id>/documents/<uuid:evidence_id>/download/", views.download, name="download"),
    path("cases/<uuid:case_id>/summary/", views.summary, name="summary"),
    path("cases/<uuid:case_id>/analyse/", views.analyse, name="analyse"),
    path("cases/<uuid:case_id>/confirm/", views.confirm, name="confirm"),
    path("cases/<uuid:case_id>/apply-fact/", views.apply_fact, name="apply_fact"),
    path("cases/<uuid:case_id>/lawyers/", views.lawyers, name="lawyers"),
    path("cases/<uuid:case_id>/lawyers/request/", views.request_lawyer, name="request_lawyer"),
    path("cases/<uuid:case_id>/lawyers/request-many/", views.request_lawyers, name="request_lawyers"),
    path("cases/<uuid:case_id>/lawyers/withdraw/", views.withdraw, name="withdraw"),
    path("cases/<uuid:case_id>/lawyers/proposals/<int:proposal_id>/choose/", views.choose_proposal, name="choose_proposal"),
    path("cases/<uuid:case_id>/messages/", views.case_messages, name="messages"),
    path("cases/<uuid:case_id>/messages/list/", views.messages_partial, name="messages_partial"),
    path("cases/<uuid:case_id>/delete/", views.delete, name="delete"),
    path("privacy/", views.privacy, name="privacy"),
    path("privacy/export/", views.export_data, name="export"),
]
