"""Sentinel-2 windows by scene id, with a checked hash.

The repository does not hold the imagery: twelve scenes of red, near infrared
and scene classification for the study frame are about 600 MB. data/source/
sentinel2-scenes.json pins every scene instead: its STAC item id, the asset
addresses, the pixel window, and the SHA-256 of the pixels of that window.
A run reads the windows from the cloud-optimised GeoTIFFs with HTTP range
requests (no account, no key), keeps them in a local cache, and stops when a
window does not match its pinned hash.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

STAC_API = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
ASSETS = {"red": "red", "nir": "nir", "scl": "scl"}    # Earth Search keys of B04, B08 and SCL
CACHE_ENV = "S2_WINDOW_CACHE"
GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif",
    "GDAL_HTTP_MAX_RETRY": "5",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "GDAL_HTTP_TIMEOUT": "60",
    "VSI_CACHE": "TRUE",
    "GDAL_CACHEMAX": 256,
}


def cache_dir(root: Path) -> Path:
    """Window cache: $S2_WINDOW_CACHE, else .cache/s2-windows beside the pipeline."""
    path = Path(os.environ[CACHE_ENV]) if os.environ.get(CACHE_ENV) else root / ".cache" / "s2-windows"
    path.mkdir(parents=True, exist_ok=True)
    return path


def array_sha256(array: np.ndarray) -> str:
    """Hash of dtype, shape and the row-major bytes: independent of file compression."""
    digest = hashlib.sha256()
    digest.update(f"{array.dtype.str}|{array.shape[0]}x{array.shape[1]}|".encode())
    digest.update(np.ascontiguousarray(array).tobytes())
    return "sha256:" + digest.hexdigest()


def stac_search(body: dict, timeout: int = 90) -> list[dict]:
    """POST /search and follow the "next" links; returns every matched item."""
    items: list[dict] = []
    url, payload = f"{STAC_API}/search", body
    while url:
        request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "openmapstack-sample"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            page = json.load(response)
        items.extend(page.get("features", []))
        following = next((link for link in page.get("links", []) if link.get("rel") == "next"), None)
        url, payload = (following["href"], following.get("body", payload)) if following else (None, None)
    return items


def read_window(href: str, window: dict) -> tuple[np.ndarray, dict]:
    """Read one window (col_off, row_off, width, height) of band 1 with range requests."""
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            with rasterio.Env(**GDAL_ENV), rasterio.open(href) as dataset:
                data = dataset.read(1, window=Window(window["col_off"], window["row_off"],
                                                     window["width"], window["height"]))
                info = {"crs": dataset.crs.to_string(), "origin_x": dataset.transform.c,
                        "origin_y": dataset.transform.f, "pixel_m": dataset.transform.a,
                        "raster_width": dataset.width, "raster_height": dataset.height,
                        "dtype": dataset.dtypes[0], "nodata": dataset.nodata}
            return data, info
        except rasterio.errors.RasterioError as error:      # transient network errors
            last_error = error
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"cannot read {href}: {last_error}")


def window_for(frame_bounds_utm: tuple[float, float, float, float], origin_x: float, origin_y: float,
               pixel_m: float, align: int = 2) -> dict:
    """Pixel window of a north-up raster that covers the bounds.

    The window is aligned to `align` pixels, so a 10 m window and the 20 m
    window of the scene classification cover exactly the same ground.
    """
    west, south, east, north = frame_bounds_utm
    col0 = int(np.floor((west - origin_x) / pixel_m / align)) * align
    row0 = int(np.floor((origin_y - north) / pixel_m / align)) * align
    col1 = int(np.ceil((east - origin_x) / pixel_m / align)) * align
    row1 = int(np.ceil((origin_y - south) / pixel_m / align)) * align
    return {"col_off": col0, "row_off": row0, "width": col1 - col0, "height": row1 - row0}


def load_pinned_window(root: Path, scene: dict, key: str) -> np.ndarray:
    """A pinned window from the cache, or from the network into the cache; hash checked."""
    asset = scene["assets"][key]
    path = cache_dir(root) / f"{scene['id']}_{key}.npy"
    if path.is_file():
        data = np.load(path)
        if array_sha256(data) == asset["sha256"]:
            return data
        path.unlink()                                       # a damaged or stale cache entry
    data, _ = read_window(asset["href"], asset["window"])
    found = array_sha256(data)
    if found != asset["sha256"]:
        raise RuntimeError(
            f"{scene['id']} {key}: the pixels read from {asset['href']} have {found}, "
            f"the pin is {asset['sha256']}. The catalogue has replaced this file; "
            "the pinned run cannot be reproduced from it.")
    temporary = path.with_suffix(".tmp.npy")
    np.save(temporary, data)
    temporary.replace(path)
    return data
