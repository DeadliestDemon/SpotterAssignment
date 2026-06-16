from django.contrib.gis.db import models as gis_models
from django.db import models


class FuelStation(models.Model):
    class GeocodeStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PROCESSING = "PROCESSING", "Processing"
        GEOCODED = "GEOCODED", "Geocoded"
        FAILED = "FAILED", "Failed"

    opis_truckstop_id = models.CharField(
        max_length=100,
        primary_key=True,
    )
    name = models.CharField(max_length=255)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=10)
    rack_id = models.CharField(max_length=255, null=True, blank=True)
    retail_price = models.DecimalField(max_digits=8, decimal_places=3)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    location = gis_models.PointField(
        geography=True,
        srid=4326,
        null=True,
        blank=True,
        spatial_index=True,
    )
    geocode_status = models.CharField(
        max_length=30,
        choices=GeocodeStatus.choices,
        default=GeocodeStatus.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.opis_truckstop_id}: {self.name}"
