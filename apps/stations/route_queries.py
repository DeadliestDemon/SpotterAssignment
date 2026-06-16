import json

from apps.stations.dtos import StationCandidate


class StationRouteService:
    ROUTE_CORRIDOR_MILES = 5

    def find_nearby(self, route_geometry, route_distance_miles):
        from django.contrib.gis.db.models import GeometryField, LineStringField
        from django.contrib.gis.measure import D
        from django.db.models import F, FloatField, Func, Value
        from django.db.models.functions import Cast

        from apps.stations.models import FuelStation

        route = self._route_linestring(route_geometry)
        route_value = Value(
            route,
            output_field=LineStringField(srid=4326),
        )
        route_geography = Value(
            route,
            output_field=LineStringField(srid=4326, geography=True),
        )

        class LineLocatePoint(Func):
            function = "ST_LineLocatePoint"
            output_field = FloatField()

        queryset = (
            FuelStation.objects.filter(
                geocode_status=FuelStation.GeocodeStatus.GEOCODED,
                location__isnull=False,
                retail_price__isnull=False,
                location__dwithin=(
                    route_geography,
                    D(mi=self.ROUTE_CORRIDOR_MILES),
                ),
            )
            .annotate(
                route_fraction=LineLocatePoint(
                    route_value,
                    Cast(F("location"), GeometryField(srid=4326)),
                )
            )
            .order_by("route_fraction", "opis_truckstop_id")
        )

        return [
            StationCandidate(
                opis_truckstop_id=station.opis_truckstop_id,
                name=station.name,
                address=station.address,
                city=station.city,
                state=station.state,
                latitude=station.latitude,
                longitude=station.longitude,
                retail_price=station.retail_price,
                mile_marker=round(
                    station.route_fraction * route_distance_miles,
                    1,
                ),
            )
            for station in queryset
        ]

    @staticmethod
    def _route_linestring(route_geometry):
        from django.contrib.gis.geos import GEOSGeometry

        try:
            route = GEOSGeometry(json.dumps(route_geometry), srid=4326)
        except (TypeError, ValueError) as exc:
            raise ValueError("Route geometry is not valid GeoJSON") from exc

        if route.geom_type != "LineString" or route.empty:
            raise ValueError("Route geometry must be a non-empty LineString")

        return route
