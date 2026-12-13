"""Smoke tests for the tile server: it loads the app and requests a few endpoints.

Requests are handled in-process by TestClient, so no port or network access is needed.
"""
from io import BytesIO

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from pyproj import CRS
from rasterio.transform import from_bounds

import planetcantile
from planetcantile import app as app_module

TMS_ID = "MarsGeographicSphere"


@pytest.fixture(scope="module")
def client():
    with TestClient(app_module.app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def mars_geotiff(tmp_path_factory):
    """A small global single-band raster in the Mars sphere geographic CRS."""
    path = tmp_path_factory.mktemp("data") / "mars.tif"
    width, height = 512, 256
    data = np.tile(np.linspace(1, 255, width).astype("uint8"), (height, 1))
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="uint8",
        crs=CRS.from_user_input("IAU_2015:49900").to_wkt(),
        transform=from_bounds(-180, -90, 180, 90, width, height),
    ) as dst:
        dst.write(data, 1)
    return str(path)


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"ping": "pong!"}


def test_tile_matrix_sets(client):
    response = client.get("/tileMatrixSets")
    assert response.status_code == 200
    served = {item["id"] for item in response.json()["tileMatrixSets"]}
    assert served == set(planetcantile.planetary_tms.list())

    response = client.get(f"/tileMatrixSets/{TMS_ID}")
    assert response.status_code == 200
    assert response.json()["id"] == TMS_ID


def test_custom_algorithms_are_registered(client):
    response = client.get("/algorithms")
    assert response.status_code == 200
    assert {"toporgb", "debug"} <= {item["id"] for item in response.json()["algorithms"]}


def test_debug_tile(client):
    response = client.get("/debug/0/0/0.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    # 256 px tile plus the 1 px border on each side
    assert Image.open(BytesIO(response.content)).size == (258, 258)


def test_cog_info_and_tile(client, mars_geotiff):
    response = client.get("/cog/info", params={"url": mars_geotiff})
    assert response.status_code == 200, response.text
    assert response.json()["width"] == 512

    response = client.get(
        f"/cog/tiles/{TMS_ID}/0/0/0.png", params={"url": mars_geotiff}
    )
    assert response.status_code == 200, response.text
    assert Image.open(BytesIO(response.content)).size == (256, 256)


def test_cog_info_requires_url(client):
    assert client.get("/cog/info").status_code == 422


@pytest.mark.skipif(app_module.UI_ENABLED, reason="TITILER_UI_ENABLED is set")
def test_docs_disabled_by_default(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
