
import math

import h3
import pytest

from geosatya.dispatch.spatial_index import (
    DEFAULT_H3_RESOLUTION,
    cell_for_location,
    cells_for_radius,
    nearby_cell_rings,
)


BHOPAL_LAT = 23.2599
BHOPAL_LON = 77.4126


def test_cell_for_location_returns_valid_h3_cell():
    cell = cell_for_location(BHOPAL_LAT, BHOPAL_LON)

    assert h3.is_valid_cell(cell)
    assert h3.get_resolution(cell) == DEFAULT_H3_RESOLUTION


def test_cells_for_radius_includes_origin_and_unique_cells():
    origin = cell_for_location(BHOPAL_LAT, BHOPAL_LON)

    cells = cells_for_radius(
        BHOPAL_LAT,
        BHOPAL_LON,
        2000,
    )

    assert origin in cells
    assert len(cells) > 0
    assert len(cells) == len(set(cells))


def test_cells_for_radius_covers_sampled_circle_boundary():
    radius_m = 2000
    cells = set(
        cells_for_radius(
            BHOPAL_LAT,
            BHOPAL_LON,
            radius_m,
        )
    )

    earth_radius = 6_371_000
    missing = []

    for bearing in range(360):
        angle = math.radians(bearing)
        angular_distance = radius_m / earth_radius

        lat1 = math.radians(BHOPAL_LAT)
        lon1 = math.radians(BHOPAL_LON)

        lat2 = math.asin(
            math.sin(lat1) * math.cos(angular_distance)
            + math.cos(lat1)
            * math.sin(angular_distance)
            * math.cos(angle)
        )

        lon2 = lon1 + math.atan2(
            math.sin(angle)
            * math.sin(angular_distance)
            * math.cos(lat1),
            math.cos(angular_distance)
            - math.sin(lat1) * math.sin(lat2),
        )

        target_cell = h3.latlng_to_cell(
            math.degrees(lat2),
            math.degrees(lon2),
            DEFAULT_H3_RESOLUTION,
        )

        if target_cell not in cells:
            missing.append(bearing)

    assert missing == []


def test_nearby_cell_rings_starts_with_origin():
    rings = list(
        nearby_cell_rings(
            BHOPAL_LAT,
            BHOPAL_LON,
            max_ring=2,
        )
    )

    origin = cell_for_location(BHOPAL_LAT, BHOPAL_LON)

    assert rings[0] == (0, (origin,))
    assert [ring_number for ring_number, _ in rings] == [0, 1, 2]


@pytest.mark.parametrize(
    "latitude, longitude",
    [
        (91, 77),
        (-91, 77),
        (23, 181),
        (23, -181),
        (float("nan"), 77),
        (23, float("inf")),
    ],
)
def test_invalid_coordinates_are_rejected(latitude, longitude):
    with pytest.raises(ValueError):
        cell_for_location(latitude, longitude)


@pytest.mark.parametrize(
    "radius",
    [
        0,
        -1,
        float("nan"),
        float("inf"),
    ],
)
def test_invalid_radius_is_rejected(radius):
    with pytest.raises(ValueError):
        cells_for_radius(
            BHOPAL_LAT,
            BHOPAL_LON,
            radius,
        )


def test_invalid_resolution_is_rejected():
    with pytest.raises(ValueError):
        cell_for_location(
            BHOPAL_LAT,
            BHOPAL_LON,
            resolution=16,
        )
