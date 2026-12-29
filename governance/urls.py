from django.urls import path

from . import views


app_name = "governance"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("appointments/", views.appointments, name="appointments"),
    path(
        "appointments/<int:assignment_id>/revoke/",
        views.revoke_appointment,
        name="revoke_appointment",
    ),
    path("audit/", views.audit_register, name="audit_register"),
]
