from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.common.exceptions import (
    ExternalServiceError,
    InvalidLocationError,
    NoReachableFuelStopError,
    RouteNotFoundError,
)
from apps.fuel_planner.optimizer import GreedyFuelOptimizer
from apps.fuel_planner.serializers import FuelPlanRequestSerializer
from apps.fuel_planner.services import FuelPlanService
from apps.routing.clients import OpenRouteServiceClient
from apps.routing.services import RoutingService
from apps.stations.clients import GoogleGeocoderClient
from apps.stations.route_queries import StationRouteService


def get_fuel_plan_service():
    return FuelPlanService(
        routing_service=RoutingService(
            geocoder=GoogleGeocoderClient(),
            routing_client=OpenRouteServiceClient(),
        ),
        station_service=StationRouteService(),
        optimizer=GreedyFuelOptimizer(),
    )


@api_view(["POST"])
def fuel_plan(request):
    serializer = FuelPlanRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        result = get_fuel_plan_service().create_plan(
            serializer.validated_data["start"],
            serializer.validated_data["finish"],
        )
    except InvalidLocationError as exc:
        return Response(
            {exc.field: [str(exc)]},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except NoReachableFuelStopError as exc:
        return Response(
            exc.as_dict(),
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except RouteNotFoundError as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    except (ExternalServiceError, ValueError) as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return Response(result.as_dict())
