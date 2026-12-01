
"""H3 helpers for progressively searching nearby worker locations.

H3 narrows the candidate pool. It does not make the final dispatch
eligibility decision. Exact distance, freshness, availability, skills,
equipment, and capacity checks must still be applied.
"""

from __future__ import annotations

from collections.abc import Iterator
from math import cos, isfinite, pi, radians, sin, asin, atan2, degrees
from typing import Any

DEFAULT_H3_RESOLUTION = 9
EARTH_RADIUS_M = 6_371_000.0
DEFAULT_BOUNDARY_SEGMENTS = 360
DEFAULT_SAFETY_MARGIN_M = 25.0


def _h3_module() -> Any:
    """Import H3 lazily."""
    try:
        import h3
    except ImportError as exc:
        raise RuntimeError(
            "H3 support requires the 'h3' package. "
            "Install it with: pip install h3"
        ) from exc

    return h3


def _validate_coordinates(
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Latitude and longitude must be numeric."
        ) from exc

    if not isfinite(lat) or not -90 <= lat <= 90:
        raise ValueError(
            "Latitude must be finite and between -90 and 90."
        )

    if not isfinite(lon) or not -180 <= lon <= 180:
        raise ValueError(
            "Longitude must be finite and between -180 and 180."
        )

    return lat, lon


def _validate_resolution(resolution: int) -> int:
    if (
        isinstance(resolution, bool)
        or not isinstance(resolution, int)
        or not 0 <= resolution <= 15
    ):
        raise ValueError(
            "H3 resolution must be an integer from 0 to 15."
        )

    return resolution


def cell_for_location(
    latitude: float,
    longitude: float,
    resolution: int = DEFAULT_H3_RESOLUTION,
) -> str:
    """Return the H3 cell containing a latitude/longitude pair."""
    lat, lon = _validate_coordinates(latitude, longitude)
    resolution = _validate_resolution(resolution)

    return _h3_module().latlng_to_cell(
        lat,
        lon,
        resolution,
    )


def _destination_point(
    latitude: float,
    longitude: float,
    distance_m: float,
    bearing_rad: float,
) -> tuple[float, float]:
    """Calculate a destination point using spherical geodesic distance."""
    angular_distance = distance_m / EARTH_RADIUS_M

    lat1 = radians(latitude)
    lon1 = radians(longitude)

    lat2 = asin(
        sin(lat1) * cos(angular_distance)
        + cos(lat1)
        * sin(angular_distance)
        * cos(bearing_rad)
    )

    lon2 = lon1 + atan2(
        sin(bearing_rad)
        * sin(angular_distance)
        * cos(lat1),
        cos(angular_distance)
        - sin(lat1) * sin(lat2),
    )

    return degrees(lat2), ((degrees(lon2) + 180) % 360) - 180


def cells_for_radius(
    latitude: float,
    longitude: float,
    radius_m: float,
    resolution: int = DEFAULT_H3_RESOLUTION,
    *,
    boundary_segments: int = DEFAULT_BOUNDARY_SEGMENTS,
    safety_margin_m: float = DEFAULT_SAFETY_MARGIN_M,
) -> tuple[str, ...]:
    """Return H3 cells overlapping a geographic search-radius polygon.

    The polygon is slightly expanded to account for its finite number of
    boundary segments and numerical/geometric approximation.

    `contain="overlap"` includes cells that intersect the polygon, rather
    than only cells whose centers fall inside it.

    This function generates candidates only. Callers must still apply
    exact coordinate-distance checks.
    """
    lat, lon = _validate_coordinates(latitude, longitude)
    resolution = _validate_resolution(resolution)

    try:
        radius = float(radius_m)
        margin = float(safety_margin_m)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Radius and safety margin must be numeric."
        ) from exc

    if not isfinite(radius) or radius <= 0:
        raise ValueError("radius_m must be a finite positive number.")

    if not isfinite(margin) or margin < 0:
        raise ValueError(
            "safety_margin_m must be finite and non-negative."
        )

    if (
        isinstance(boundary_segments, bool)
        or not isinstance(boundary_segments, int)
        or not 36 <= boundary_segments <= 4096
    ):
        raise ValueError(
            "boundary_segments must be an integer from 36 to 4096."
        )

    h3 = _h3_module()

    if not hasattr(h3, "polygon_to_cells_experimental"):
        raise RuntimeError(
            "The installed H3 version does not support "
            "polygon_to_cells_experimental."
        )

    # Expand the polygon slightly so its straight boundary edges do not
    # cut inside the intended search circle.
    half_angle = pi / boundary_segments
    polygon_radius = (
        (radius + margin) / cos(half_angle)
    )

    boundary = []

    for index in range(boundary_segments):
        bearing = 2 * pi * index / boundary_segments

        boundary.append(
            _destination_point(
                lat,
                lon,
                polygon_radius,
                bearing,
            )
        )

    polygon = h3.LatLngPoly(boundary)

    cells = h3.polygon_to_cells_experimental(
        polygon,
        resolution,
        contain="overlap",
    )

    return tuple(sorted(cells))


def nearby_cell_rings(
    latitude: float,
    longitude: float,
    max_ring: int,
    resolution: int = DEFAULT_H3_RESOLUTION,
) -> Iterator[tuple[int, tuple[str, ...]]]:
    """Yield the origin cell followed by surrounding H3 rings."""
    lat, lon = _validate_coordinates(latitude, longitude)
    resolution = _validate_resolution(resolution)

    if (
        isinstance(max_ring, bool)
        or not isinstance(max_ring, int)
        or max_ring < 0
    ):
        raise ValueError(
            "max_ring must be a non-negative integer."
        )

    h3 = _h3_module()

    origin = h3.latlng_to_cell(
        lat,
        lon,
        resolution,
    )

    yield 0, (origin,)

    for ring in range(1, max_ring + 1):
        cells = tuple(
            sorted(h3.grid_ring(origin, ring))
        )

        if cells:
            yield ring, cells
