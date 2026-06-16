import hashlib
from decimal import Decimal, ROUND_HALF_UP

from django.core.cache import cache

from apps.fuel_planner.dtos import FuelPlanResult
from apps.routing.dtos import RouteResult

GALLON_QUANTUM = Decimal("0.01")
CURRENCY_QUANTUM = Decimal("0.01")


class FuelPlanService:
    ROUTE_CACHE_TIMEOUT_SECONDS = 60 * 60
    MPG = Decimal("10")

    def __init__(
        self,
        routing_service,
        station_service,
        optimizer,
        route_cache=cache,
    ):
        self.routing_service = routing_service
        self.station_service = station_service
        self.optimizer = optimizer
        self.route_cache = route_cache

    def create_plan(self, start, finish):
        route = self._get_route(start, finish)
        candidates = self.station_service.find_nearby(
            route.geometry,
            route.distance_miles,
        )
        optimization = self.optimizer.optimize(
            candidates,
            route.distance_miles,
        )
        candidates_by_id = {
            str(candidate.opis_truckstop_id): candidate
            for candidate in candidates
        }
        fuel_stops = [
            self._serialize_stop(
                stop,
                candidates_by_id[stop.opis_truckstop_id],
            )
            for stop in optimization.fuel_stops
        ]

        total_gallons_needed = (
            Decimal(str(route.distance_miles)) / self.MPG
        ).quantize(GALLON_QUANTUM, rounding=ROUND_HALF_UP)

        return FuelPlanResult(
            route_distance_miles=route.distance_miles,
            total_gallons_needed=total_gallons_needed,
            total_fuel_cost=optimization.total_fuel_cost.quantize(
                CURRENCY_QUANTUM,
                rounding=ROUND_HALF_UP,
            ),
            fuel_stops=fuel_stops,
            route_geojson=route.geometry,
            fuel_stop_markers=[
                {
                    "opis_truckstop_id": stop["opis_truckstop_id"],
                    "latitude": stop["latitude"],
                    "longitude": stop["longitude"],
                    "mile_marker": stop["mile_marker"],
                }
                for stop in fuel_stops
            ],
        )

    def _get_route(self, start, finish):
        cache_key = self._route_cache_key(start, finish)
        cached_route = self.route_cache.get(cache_key)
        if cached_route is not None:
            return RouteResult(
                distance_miles=cached_route["distance_miles"],
                geometry=cached_route["geometry"],
            )

        route = self.routing_service.plan_route(start, finish)
        self.route_cache.set(
            cache_key,
            {
                "distance_miles": route.distance_miles,
                "geometry": route.geometry,
            },
            self.ROUTE_CACHE_TIMEOUT_SECONDS,
        )
        return route

    @staticmethod
    def _route_cache_key(start, finish):
        normalized = "|".join(
            " ".join(location.lower().split())
            for location in (start, finish)
        )
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return f"fuel-route:{digest}"

    @staticmethod
    def _serialize_stop(stop, candidate):
        return {
            "opis_truckstop_id": stop.opis_truckstop_id,
            "name": candidate.name,
            "address": candidate.address,
            "city": candidate.city,
            "state": candidate.state,
            "latitude": stop.latitude,
            "longitude": stop.longitude,
            "mile_marker": stop.mile_marker,
            "price_per_gallon": float(stop.retail_price),
            "gallons_bought": float(stop.gallons_bought),
            "cost": float(stop.cost),
        }
