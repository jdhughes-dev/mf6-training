#!/usr/bin/env python
"""Write the synthetic-valley truth dataset from a run of the truth model.

The heads in every cell at the end of each stress period, the aquifer
properties, and the observed series go in
examples/data/synthetic-valley/data/synthetic_valley_truth.nc, for sampling
true observations. The hydraulic conductivity, layer bottoms, idomain, and
heads are also given on the structured grid, each structured cell a block of
truth cells. Run inside the pixi environment after running the model, e.g.

    python scripts/write_truth.py --model <run>
"""

import argparse
import pathlib as pl

import flopy
import numpy as np
import pandas as pd
import xarray as xr
from sv_surface import DATA_ROOT
from update_structured_models import blocks, upscaled_aquifer

MODEL = DATA_ROOT / "synthetic-valley-truth-advanced-annual"
DEST = DATA_ROOT / "data/synthetic_valley_truth.nc"
# rows and columns of the structured grid
STRUCTURED_SHAPE = (40, 25)
# heads at or above this are dry or inactive cells
HDRY = 1.0e20


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--model", type=pl.Path, default=MODEL, help="model run")
    parser.add_argument("--dest", type=pl.Path, default=DEST, help="NetCDF file")
    args = parser.parse_args(argv)

    sim = flopy.mf6.MFSimulation.load(
        sim_ws=args.model, verbosity_level=0, load_only=["dis", "npf"]
    )
    gwf = sim.get_model()
    dis = gwf.dis
    nlay, nrow, ncol = dis.nlay.data, dis.nrow.data, dis.ncol.data
    grid = gwf.modelgrid
    idomain = dis.idomain.array

    hds = flopy.utils.HeadFile(args.model / "sv.hds")
    times = np.array(hds.get_times())
    head = np.array([hds.get_data(totim=t) for t in times])
    head[np.abs(head) >= HDRY] = np.nan
    head[:, idomain <= 0] = np.nan

    # the structured grid: properties as the structured models have them, and
    # the mean head of the wet, active truth cells in each structured cell
    srow, scol = STRUCTURED_SHAPE
    k_s, botm_s, idomain_s, _ = upscaled_aquifer(srow, scol)
    head_s = np.nanmean(blocks(head, srow, scol), axis=-1)
    head_s[:, idomain_s <= 0] = np.nan
    shape_s = (nlay, srow, scol)

    dims = ("layer", "y", "x")
    dims_s = ("layer", "row", "column")
    ds = xr.Dataset(
        {
            "heads": (("time", *dims), head.astype(np.float32)),
            "top": (("y", "x"), dis.top.array),
            "bottom": (dims, dis.botm.array),
            "idomain": (dims, idomain),
            "k": (dims, gwf.npf.k.array),
            "clay": (("y", "x"), (idomain[2] > 0).astype(np.int8)),
            "heads_structured": (
                ("time", *dims_s),
                head_s.reshape(len(times), *shape_s).astype(np.float32),
            ),
            "bottom_structured": (dims_s, botm_s.reshape(shape_s)),
            "idomain_structured": (dims_s, idomain_s.reshape(shape_s)),
            "k_structured": (dims_s, k_s.reshape(shape_s)),
        },
        coords={
            "time": times,
            "layer": np.arange(1, nlay + 1),
            "y": grid.ycellcenters[:, 0],
            "x": grid.xcellcenters[0],
            "row": np.arange(1, srow + 1),
            "column": np.arange(1, scol + 1),
        },
    )
    notes = {
        "heads": "m, head at the end of each stress period",
        "top": "m, top of layer 1",
        "bottom": "m, bottom of each layer",
        "idomain": "1 active; -1 a layer 3 pass-through cell where there is no clay",
        "k": (
            "m/d, horizontal hydraulic conductivity; the clay's vertical "
            "hydraulic conductivity in layer 3 where there is clay"
        ),
        "clay": "1 where the clay confining unit (layer 3) is present",
        "heads_structured": "m, mean head of the truth cells in each structured cell",
        "bottom_structured": "m, bottom of each layer of the structured models",
        "idomain_structured": "idomain of the structured models",
        "k_structured": "m/d, hydraulic conductivity of the structured models",
    }
    for name, note in notes.items():
        ds[name].attrs["description"] = note
    ds["x"].attrs["units"] = ds["y"].attrs["units"] = "m"
    ds["time"].attrs["units"] = "days since 1962-01-01"

    # the observed series, one variable per observation, on the output times
    for csv in sorted(args.model.glob("*.csv")):
        if "budget" in csv.name:
            continue
        obs = pd.read_csv(csv, index_col=0)
        for name in obs.columns:
            values = obs[name].reindex(times).to_numpy()
            ds[f"obs_{name.lower()}"] = ("time", values)
            ds[f"obs_{name.lower()}"].attrs["source"] = csv.name

    ds.attrs["source"] = (
        f"{args.model.name} run with MODFLOW 6, {nrow} rows by {ncol} columns; "
        f"written by scripts/write_truth.py"
    )
    encoding = {v: {"zlib": True} for v in ds.data_vars}
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    ds.to_netcdf(args.dest, encoding=encoding)
    print(f"{args.dest.name}: {len(times)} times, {nlay} layers, {nrow} x {ncol} cells")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
