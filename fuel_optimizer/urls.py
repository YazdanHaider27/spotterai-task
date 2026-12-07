"""URL routing for fuel_optimizer API endpoints."""

from django.urls import path

from fuel_optimizer.views import HealthCheckView, OptimizeRouteView

urlpatterns = [
    path("optimize-route/", OptimizeRouteView.as_view(), name="optimize-route"),
    path("health/", HealthCheckView.as_view(), name="health-check"),
]
