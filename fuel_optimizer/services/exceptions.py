"""Domain exceptions for the fuel route optimizer."""


class FuelOptimizerError(Exception):
    """Base exception for fuel route optimization failures."""


class InvalidLocationError(FuelOptimizerError):
    """Raised when a supplied location is invalid or outside the USA."""


class LocationNotFoundError(FuelOptimizerError):
    """Raised when a location cannot be geocoded."""


class RoutingServiceError(FuelOptimizerError):
    """Raised when an external routing or geocoding service fails."""


class NoFeasibleRouteError(FuelOptimizerError):
    """Raised when no valid refueling plan satisfies the 500-mile range limit."""
