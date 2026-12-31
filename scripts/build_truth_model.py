#!/usr/bin/env python
"""Build the synthetic-valley truth model on a regular grid of TRUTH_CELL cells.

The truth is the annual advanced model, with the lake, unsaturated zone,
stream, Water Mover, and multi-aquifer wells, on 120 rows by 75 columns of
50.8 m cells. It is built by scripts/build_vg_models.py from the aquifer
dataset, the land surface raster, and the structured advanced model, and
starts from its own steady-state heads. Run inside the pixi environment, e.g.

    python scripts/build_truth_model.py
"""

import argparse
import pathlib as pl
import tempfile

import flopy
from build_vg_models import build
from sv_surface import DATA_ROOT, LENGTH, TRUTH_CELL, WIDTH

NAME = "synthetic-valley-truth-advanced-annual"


def square_grid(ws):
    """Write a one-layer DISV model of the truth grid's cells, numbered row by
    row from the north; returns (rows, columns)."""
    nrow, ncol = round(LENGTH / TRUTH_CELL), round(WIDTH / TRUTH_CELL)
    vertices, cell2d = [], []
    for i in range(nrow + 1):
        for j in range(ncol + 1):
            vertices.append((len(vertices), j * TRUTH_CELL, LENGTH - i * TRUTH_CELL))
    for i in range(nrow):
        for j in range(ncol):
            iv = i * (ncol + 1) + j
            cell2d.append(
                (
                    i * ncol + j,
                    (j + 0.5) * TRUTH_CELL,
                    LENGTH - (i + 0.5) * TRUTH_CELL,
                    4,
                    iv,
                    iv + 1,
                    iv + ncol + 2,
                    iv + ncol + 1,
                )
            )
    sim = flopy.mf6.MFSimulation(sim_name="sv", sim_ws=ws, write_headers=False)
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
    return nrow, ncol


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--dest",
        type=pl.Path,
        default=DATA_ROOT,
        help="directory to write the model in (default: the repository data)",
    )
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        shape = square_grid(pl.Path(tmp))
        build("advanced", pl.Path(tmp), args.dest / NAME, "none", shape)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
