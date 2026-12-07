"""Database models for fuel stations and cached geocoding lookups."""

from django.db import models


class FuelStation(models.Model):
    """US fuel station sourced from the OPIS fuel price dataset."""

    opis_id = models.IntegerField(unique=True, db_index=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=120, db_index=True)
    state = models.CharField(max_length=10, db_index=True)
    rack_id = models.IntegerField(null=True, blank=True)
    retail_price = models.DecimalField(max_digits=12, decimal_places=8)
    latitude = models.FloatField(db_index=True)
    longitude = models.FloatField(db_index=True)

    class Meta:
        ordering = ["opis_id"]
        indexes = [
            models.Index(fields=["latitude", "longitude"], name="idx_station_lat_lon"),
            models.Index(fields=["state", "city"], name="idx_station_state_city"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state}) - ${self.retail_price:.3f}"


class GeocodeCache(models.Model):
    """Persistent cache for Nominatim geocoding results."""

    query_key = models.CharField(max_length=255, unique=True, db_index=True)
    display_name = models.CharField(max_length=500)
    latitude = models.FloatField()
    longitude = models.FloatField()
    country_code = models.CharField(max_length=10)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.query_key} -> ({self.latitude}, {self.longitude})"
