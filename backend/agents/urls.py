from django.urls import path

from . import views

app_name = "agents"
urlpatterns = [
    path("app/cases/<uuid:case_id>/agents/prepare/", views.prepare, name="prepare"),
    path("app/cases/<uuid:case_id>/agents/jobs/<uuid:job_id>/", views.case_job, name="case_job"),
    path("app/cases/<uuid:case_id>/interview/", views.interview, name="interview"),
    path("app/cases/<uuid:case_id>/interview/answer/", views.interview_answer, name="interview_answer"),
    path("lawyer/cases/<uuid:case_id>/agents/brief/", views.brief, name="brief"),
    path("lawyer/cases/<uuid:case_id>/agents/brief/<uuid:job_id>/", views.brief_job, name="brief_job"),
]
