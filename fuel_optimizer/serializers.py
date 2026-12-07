"""DRF serializers for the Fuel Route Optimizer API."""

from rest_framework import serializers


class OptimizeRouteRequestSerializer(serializers.Serializer):
    """Validates start and finish location strings for route optimization."""

    start = serializers.CharField(
        max_length=255,
        allow_blank=False,
        trim_whitespace=True,
        help_text="Starting location within the USA (e.g., 'New York, NY').",
    )
    finish = serializers.CharField(
        max_length=255,
        allow_blank=False,
        trim_whitespace=True,
        help_text="Destination location within the USA (e.g., 'Chicago, IL').",
    )

    def validate_start(self, value: str) -> str:
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Start location is too short.")
        return value.strip()

    def validate_finish(self, value: str) -> str:
        if len(value.strip()) < 2:
            raise serializers.ValidationError("Finish location is too short.")
        return value.strip()
