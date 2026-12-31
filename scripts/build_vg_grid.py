#!/usr/bin/env python
"""Build the synthetic-valley Voronoi grid with modflow-grid-utils.

The cells are smaller along the stream, around the three pumping wells, and
over the lake at its largest extent (LAKE_EXTENT in scripts/sv_surface.py),
whose shore lies on the cell faces, so each cell is wholly in the lake or out
of it. The mesh is smoothed (Laplacian) before the Voronoi cells are made. The
grid is written as the discretization (DISV) file of a one-layer model, which
scripts/build_vg_models.py reads with --grid. Run inside the pixi environment,
e.g.

    python scripts/build_vg_grid.py --dest <dir>
"""

import argparse
import pathlib as pl

import flopy
import mgu
import numpy as np
from shapely.geometry import Polygon
from sv_surface import LENGTH, WIDTH, Surface

FT2M = 1.0 / 3.28081
# m, the approximate cell size along the model boundary, along the stream, and
# over the lake
BOUNDARY_SIZE, STREAM_SIZE, LAKE_SIZE = 100.0, 25.0, 40.0
# m, the radius of the ring of small cells around each well, the number of
# points on it, and the largest triangle area there (m2) from which the cells
# are built
WELL_RADIUS, WELL_POINTS, WELL_AREA = 100.0, 36, 500.0
# m, how far beyond the shore the lake's small cells reach
LAKE_BUFFER = 2.0 * LAKE_SIZE
# m, points closer than this, where the band around the lake meets the model
# boundary, are merged so they leave no tiny cells
MERGE_DISTANCE = 0.25 * LAKE_SIZE


def feet(points):
    return np.array(points, dtype=float) * FT2M


BOUNDARY = np.array([(0.0, 0.0), (0.0, LENGTH), (WIDTH, LENGTH), (WIDTH, 0.0)])
STREAM = feet([(4250.0, 8750.0), (4250.0, 0.0)])
STREAM_BOX = feet([(3500.0, 0.0), (3500.0, 9500.0), (5000.0, 9500.0), (5000.0, 0.0)])
WELLS = feet([(7250.0, 17250.0), (7750.0, 2750.0), (2750.0, 3750.0)])
# a point inside the box around the stream
STREAM_POINT = (1200.0, 150.0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dest", type=pl.Path, required=True, help="grid directory")
    args = parser.parse_args(argv)
    args.dest.mkdir(parents=True, exist_ok=True)

    shore = Surface().shoreline()
    # the band of small cells around the lake, inside the model area
    lake_area = shore.buffer(LAKE_BUFFER, join_style="mitre").simplify(LAKE_SIZE / 4)
    lake_area = lake_area.intersection(Polygon(BOUNDARY))

    geometry = mgu.Geometry()
    geometry.add_polygon(BOUNDARY, spacing=BOUNDARY_SIZE)
    geometry.add_polygon(STREAM_BOX, spacing=STREAM_SIZE)
    geometry.add_line(STREAM, spacing=STREAM_SIZE)
    geometry.add_region(*STREAM_POINT, attribute=10, area_limit=STREAM_SIZE**2)
    geometry.add_polygon(np.array(lake_area.exterior.coords[:-1]), spacing=LAKE_SIZE)
    geometry.add_face_polygon(np.array(shore.exterior.coords[:-1]), spacing=LAKE_SIZE)
    p = shore.representative_point()
    geometry.add_region(p.x, p.y, attribute=11, area_limit=LAKE_SIZE**2)
    for n, (x, y) in enumerate(WELLS):
        geometry.add_ring(
            x, y, WELL_RADIUS, WELL_POINTS, attribute=n, area_limit=WELL_AREA
        )
    mesh = mgu.generate(
        geometry,
        maximum_area=BOUNDARY_SIZE**2,
        minimum_angle=30.0,
        merge_distance=MERGE_DISTANCE,
        conforming_delaunay=True,
    )
    # Laplacian smoothing moves the free vertices, so more lines between cell
    # centers cross their shared faces; the vertices of the shore, stream, and
    # well rings stay. It leaves fewer faces missed than Lloyd's method, which
    # also splits a cell at the shore near the western edge
    mesh = mgu.improve(mesh, smoothing="laplacian")
    grid = mgu.voronoi(mgu.move_to_boundary(mesh))

    vertices = grid.disv_vertices()
    cell2d = grid.disv_cell2d()
    sim = flopy.mf6.MFSimulation(sim_name="sv", sim_ws=args.dest, write_headers=False)
    flopy.mf6.ModflowTdis(sim)
    flopy.mf6.ModflowIms(sim)
    gwf = flopy.mf6.ModflowGwf(sim, modelname="sv")
    flopy.mf6.ModflowGwfdisv(
        gwf,
        nlay=1,
        ncpl=len(cell2d),
        nvert=len(vertices),
        top=0.0,
        botm=-1.0,
        vertices=vertices,
        cell2d=cell2d,
    )
    sim.write_simulation(silent=True)
    print(f"{args.dest.name}: {len(cell2d)} cells")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
