from django.urls import path

from . import accuracy_views, views

app_name = "console"
urlpatterns = [
    path("", views.overview, name="overview"),
    path("ai-test/", views.ai_test, name="ai_test"),
    path("lawyers/", views.lawyers, name="lawyers"),
    path("lawyers/import/", views.lawyer_import, name="lawyer_import"),
    path("lawyers/import/template.csv", views.lawyer_import_template, name="lawyer_import_template"),
    path("lawyers/<int:pk>/verify/", views.verify_lawyer, name="verify_lawyer"),
    path("lawyers/<int:pk>/check/", views.lawyer_check, name="lawyer_check"),
    path("lawyers/<int:pk>/documents/<int:doc_id>/", views.lawyer_document, name="lawyer_document"),
    path("lawyers/<int:pk>/documents/<int:doc_id>/report/", views.lawyer_doc_report, name="lawyer_doc_report"),
    path("ai-review/", views.ai_review, name="ai_review"),
    path("ai-review/<int:pk>/done/", views.mark_reviewed, name="mark_reviewed"),
    path("requests/", views.data_requests, name="requests"),
    path("requests/<int:pk>/complete/", views.complete_request, name="complete_request"),
    path("audit/", views.audit, name="audit"),
    path("ai/", views.ai_agents, name="ai"),
    path("ai/accuracy/", accuracy_views.accuracy, name="accuracy"),
    path("ai/accuracy/run/", accuracy_views.accuracy_run, name="accuracy_run"),
    path("ai/accuracy/<int:pk>/status/", accuracy_views.accuracy_status, name="accuracy_status"),
    path("security/", views.security_status, name="security"),
    path("reset-demo/", views.reset_demo, name="reset_demo"),
]
