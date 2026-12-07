"""Thin DRF API views for fuel route optimization."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from fuel_optimizer.models import FuelStation
from fuel_optimizer.serializers import OptimizeRouteRequestSerializer
from fuel_optimizer.services.exceptions import (
    InvalidLocationError,
    LocationNotFoundError,
    NoFeasibleRouteError,
    RoutingServiceError,
)
from fuel_optimizer.services.route_optimizer import build_optimized_route_response


class OptimizeRouteView(APIView):
    """Calculate the minimum-cost refueling plan along a US driving route."""

    def post(self, request):
        serializer = OptimizeRouteRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    "success": False,
                    "error": "Invalid request payload.",
                    "details": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        start = serializer.validated_data["start"]
        finish = serializer.validated_data["finish"]

        try:
            payload = build_optimized_route_response(start=start, finish=finish)
        except (InvalidLocationError, LocationNotFoundError) as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except NoFeasibleRouteError as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except RoutingServiceError as exc:
            return Response(
                {"success": False, "error": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(payload, status=status.HTTP_200_OK)


class HealthCheckView(APIView):
    """Lightweight health check reporting loaded station count."""

    def get(self, request):
        return Response(
            {
                "status": "ok",
                "stations_loaded": FuelStation.objects.count(),
            },
            status=status.HTTP_200_OK,
        )
