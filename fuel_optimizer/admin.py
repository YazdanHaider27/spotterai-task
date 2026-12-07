"""Admin registrations for fuel stations and geocode cache."""

from django.contrib import admin

from fuel_optimizer.models import FuelStation, GeocodeCache


@admin.register(FuelStation)
class FuelStationAdmin(admin.ModelAdmin):
    list_display = ("opis_id", "name", "city", "state", "retail_price", "latitude", "longitude")
    list_filter = ("state",)
    search_fields = ("opis_id", "name", "city", "state", "address")


@admin.register(GeocodeCache)
class GeocodeCacheAdmin(admin.ModelAdmin):
    list_display = ("query_key", "display_name", "country_code", "latitude", "longitude", "updated_at")
    search_fields = ("query_key", "display_name")
