class ExternalServiceError(Exception):
    pass


class InvalidLocationError(Exception):
    def __init__(self, field, location):
        self.field = field
        self.location = location
        super().__init__(f"Could not geocode {field} location: {location}")


class RouteNotFoundError(Exception):
    pass


class NoReachableFuelStopError(Exception):
    code = "NO_REACHABLE_FUEL_STOP"
    message = (
        "No geocoded fuel station was found within 500 miles "
        "of the route segment."
    )

    def __init__(self):
        super().__init__(self.message)

    def as_dict(self):
        return {
            "error": self.code,
            "message": self.message,
        }
