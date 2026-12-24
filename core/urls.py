from django.urls import path
from core.views.incidents import create_panic_case
from core.views.dashboard import dashboard_view
from core.views.incidents import create_panic_case

urlpatterns = [
    path("", dashboard_view, name="dashboard"),
    path("dashboard/", dashboard_view, name="dashboard-alias"),
    path("api/incidents/panic/", create_panic_case, name="api-panic-create"),
]
