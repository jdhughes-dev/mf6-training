#!/usr/bin/env python
"""Write the synthetic-valley features the grids are built around to GeoJSON.

The model boundary, the stream, the three pumping wells, and the lake shore at
its largest extent are written as one feature each, named in the "name"
column, to examples/data/synthetic-valley/data/synthetic_valley_features.geojson,
which the modflow-grid-utils notebooks read. Run inside the pixi environment,
e.g.

    python scripts/write_features.py
"""

import argparse
import pathlib as pl

import geopandas as gpd
from build_vg_grid import BOUNDARY, STREAM, WELLS
from shapely.geometry import LineString, Point, Polygon
from sv_surface import DATA_ROOT, Surface

# the pumping wells in the order of WELLS: the two multi-aquifer wells, by their
# boundnames in the advanced model, and the well of the prediction period
WELL_NAMES = ("reilly", "prediction", "vc")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--dest",
        type=pl.Path,
        default=DATA_ROOT / "data/synthetic_valley_features.geojson",
        help="GeoJSON file",
    )
    args = parser.parse_args(argv)

    names = ["boundary", "stream", *WELL_NAMES, "lake"]
    geometry = [
        Polygon(BOUNDARY),
        LineString(STREAM),
        *(Point(x, y) for x, y in WELLS),
        Surface().shoreline(),
    ]
    kind = ["boundary", "stream", "well", "well", "well", "lake"]
    frame = gpd.GeoDataFrame({"name": names, "kind": kind}, geometry=geometry)
    frame.to_file(args.dest, driver="GeoJSON")
    print(f"{args.dest.name}: {len(frame)} features")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
