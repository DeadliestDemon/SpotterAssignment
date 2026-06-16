from django.contrib import admin
from django.urls import path

from apps.fuel_planner.views import fuel_plan
from .views import health


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health", health, name="health"),
    path("api/v1/fuel-plan", fuel_plan, name="fuel-plan"),
]
