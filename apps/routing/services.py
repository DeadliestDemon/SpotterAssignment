from apps.common.exceptions import ExternalServiceError, InvalidLocationError
from apps.routing.dtos import Coordinates


class RoutingService:
    def __init__(self, geocoder, routing_client):
        self.geocoder = geocoder
        self.routing_client = routing_client

    def plan_route(self, start_location, finish_location):
        start = self._geocode_location("start", start_location)
        finish = self._geocode_location("finish", finish_location)
        return self.routing_client.get_route(start, finish)

    def _geocode_location(self, field, location):
        result = self.geocoder.geocode_location(location)
        if not result.succeeded:
            if result.quota_exceeded or result.fatal_error:
                raise ExternalServiceError(result.error)
            raise InvalidLocationError(field, location)

        return Coordinates(
            latitude=result.latitude,
            longitude=result.longitude,
        )
