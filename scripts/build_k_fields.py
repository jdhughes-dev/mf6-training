#!/usr/bin/env python
"""Write the synthetic-valley aquifer properties on the truth grid.

The hydraulic conductivity of the upper aquifer (layers 1 and 2) and of the
lower aquifer (layers 4 and 5) are spatially correlated random fields made by
moving average (pypestutils fieldgen2d_sva), one for each aquifer; the lower
aquifer's is chosen to be high at the pumping and prediction wells. The clay
(layer 3), its vertical hydraulic conductivity, and the layer bottoms are
interpolated from the source dataset, the original structured truth, except the
flat bottom of layer 1, which is below the lake floor. Layer 3 cells without clay are
vertical pass-through cells (idomain -1) with no thickness. Run inside the
pixi environment, e.g.

    python scripts/build_k_fields.py
"""

import argparse
import pathlib as pl

import numpy as np
import xarray as xr
from pypestutils.pestutilslib import PestUtilsLib
from scipy.interpolate import RegularGridInterpolator
from scipy.ndimage import distance_transform_edt
from sv_surface import AQUIFER, DATA_ROOT, LAYER1_BOTTOM, LENGTH, TRUTH_CELL, WIDTH

# the original structured truth (40 rows by 25 columns)
SOURCE = DATA_ROOT / "data/synthetic_valley_source.nc"
NLAY = 5
UPPER, CLAY, LOWER = (0, 1), 2, (3, 4)
# the mean and standard deviation of log10 K of the upper aquifer, those of
# layers 1 and 2 of the source dataset (a geometric mean of 63.6 m/d)
UPPER_LOG_MEAN, LOG_SD = 1.8033, 0.1644
# the lower aquifer is this many times as conductive as the upper aquifer
LOWER_K_MULTIPLIER = 7.0
# m, the sizes of the long- and short-range exponential averaging functions,
# and the share of the variance in the short-range field; together they
# reproduce the semivariogram of the source dataset's log10 K
LONG_AA, SHORT_AA, SHORT_SHARE = 500.0, 75.0, 0.2
# random number seeds of the upper and lower aquifer fields; the short-range
# field of each uses the seed plus one; LOWER_SEED is the first seed from
# 20261230 that meets the well rule below, so the search ends at once
UPPER_SEED, LOWER_SEED = 20261229, 20261722
# m, the two pumping wells (reilly and vc) and the prediction well, all in the
# lower aquifer; its seed is the first, counting up by two from LOWER_SEED,
# whose mean log10 K within WELL_RADIUS of every well is at or above the
# WELL_PERCENTILE of the field
WELLS = ((2209.8, 5257.8), (838.2, 1143.0), (2362.2, 838.2))
WELL_RADIUS, WELL_PERCENTILE = 150.0, 80.0
MAX_SEED_TRIES = 2000


def grid_centers():
    """x and y of the truth grid cell centers, row by row from the north."""
    ncol, nrow = round(WIDTH / TRUTH_CELL), round(LENGTH / TRUTH_CELL)
    x = (np.arange(ncol) + 0.5) * TRUTH_CELL
    y = LENGTH - (np.arange(nrow) + 0.5) * TRUTH_CELL
    return x, y


def moving_average(lib, x, y, aa, seed):
    """One standardized field of exponential moving average size ``aa``."""
    n = x.size
    lib.initialize_randgen(seed)
    z = lib.fieldgen2d_sva(
        x,
        y,
        np.full(n, TRUTH_CELL * TRUTH_CELL),
        np.ones(n, dtype=int),
        np.zeros(n),
        np.ones(n),
        np.full(n, aa),
        np.ones(n),
        np.zeros(n),
        "none",
        "exp",
        1.0,
        1,
    )[:, 0]
    return (z - z.mean()) / z.std()


def log_k_field(lib, x, y, log_mean, seed):
    """log10 K with the given mean and LOG_SD, from a long- and a short-range field."""
    z = np.sqrt(1.0 - SHORT_SHARE) * moving_average(lib, x, y, LONG_AA, seed)
    z += np.sqrt(SHORT_SHARE) * moving_average(lib, x, y, SHORT_AA, seed + 1)
    return log_mean + LOG_SD * (z - z.mean()) / z.std()


def lower_log_k_field(lib, x, y, log_mean):
    """log10 K of the lower aquifer, high at the wells; returns it and its seed."""
    near = [np.hypot(x - wx, y - wy) <= WELL_RADIUS for wx, wy in WELLS]
    for n in range(MAX_SEED_TRIES):
        seed = LOWER_SEED + 2 * n
        field = log_k_field(lib, x, y, log_mean, seed)
        cutoff = np.percentile(field, WELL_PERCENTILE)
        if all(field[m].mean() >= cutoff for m in near):
            return field, seed
    raise RuntimeError(f"no seed in {MAX_SEED_TRIES} tries puts every well in high K")


def interpolate(values, tx, ty, x, y):
    """Bilinear interpolation of a structured (row, column) array to points.

    Points beyond the outer cell centers take the value at the edge.
    """
    interp = RegularGridInterpolator((ty[::-1], tx), values[::-1])
    pts = np.column_stack(
        [np.clip(y, ty.min(), ty.max()), np.clip(x, tx.min(), tx.max())]
    )
    return interp(pts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dest", type=pl.Path, default=AQUIFER, help="NetCDF file")
    args = parser.parse_args(argv)

    x, y = grid_centers()
    nrow, ncol = y.size, x.size
    xx, yy = np.meshgrid(x, y)
    xx, yy = xx.ravel(), yy.ravel()

    lib = PestUtilsLib()
    upper = log_k_field(lib, xx, yy, UPPER_LOG_MEAN, UPPER_SEED)
    lower, lower_seed = lower_log_k_field(
        lib, xx, yy, UPPER_LOG_MEAN + np.log10(LOWER_K_MULTIPLIER)
    )
    lib.free_all_memory()

    source = xr.open_dataset(SOURCE)
    tx, ty = source["x"].values, source["y"].values
    # the clay is where the interpolated clay indicator is at least one half
    clay = interpolate(source["clay_location"].values.astype(float), tx, ty, xx, yy)
    clay = clay >= 0.5
    # the clay's vertical K is interpolated in log10, with the cells outside the
    # clay taking the value of the nearest clay cell first
    kv = source["clay_kv"].values
    outside = source["clay_location"].values != 1
    _, (ii, jj) = distance_transform_edt(outside, return_indices=True)
    clay_kv = 10.0 ** interpolate(np.log10(kv[ii, jj]), tx, ty, xx, yy)

    botm = np.array(
        [
            interpolate(source[f"bottom_layer{k + 1}"].values, tx, ty, xx, yy)
            for k in range(NLAY)
        ]
    )
    # layer 1 has a flat bottom below the lake floor
    botm[0] = LAYER1_BOTTOM
    idomain = np.ones((NLAY, xx.size), dtype=np.int8)
    k = np.empty((NLAY, xx.size))
    for n in range(xx.size):
        for lay in UPPER:
            k[lay, n] = 10.0 ** upper[n]
        for lay in LOWER:
            k[lay, n] = 10.0 ** lower[n]
        if clay[n]:
            k[CLAY, n] = clay_kv[n]
        else:
            # a pass-through cell takes the bottom of layer 2, so layer 4
            # starts there and the lower aquifer fills the place of the clay
            k[CLAY, n] = 10.0 ** lower[n]
            idomain[CLAY, n] = -1
            botm[CLAY, n] = botm[CLAY - 1, n]

    shape = (NLAY, nrow, ncol)
    ds = xr.Dataset(
        {
            "k": (("layer", "y", "x"), k.reshape(shape)),
            "botm": (("layer", "y", "x"), botm.reshape(shape)),
            "idomain": (("layer", "y", "x"), idomain.reshape(shape)),
            "clay": (("y", "x"), clay.reshape(nrow, ncol).astype(np.int8)),
        },
        coords={"layer": np.arange(1, NLAY + 1), "y": y, "x": x},
    )
    notes = {
        "k": (
            "m/d, horizontal hydraulic conductivity; the clay's vertical "
            "hydraulic conductivity in layer 3 where there is clay"
        ),
        "botm": "m, bottom of each layer",
        "idomain": "1 active; -1 a layer 3 pass-through cell where there is no clay",
        "clay": "1 where the clay confining unit (layer 3) is present",
    }
    for name, note in notes.items():
        ds[name].attrs["description"] = note
    ds["x"].attrs["units"] = ds["y"].attrs["units"] = "m"
    ds.attrs["source"] = (
        f"scripts/build_k_fields.py; {nrow} rows by {ncol} columns of "
        f"{TRUTH_CELL} m cells; K by moving average (pypestutils fieldgen2d_sva), "
        f"seeds {UPPER_SEED} (upper aquifer) and {lower_seed} (lower aquifer)"
    )
    ds.to_netcdf(args.dest, encoding={v: {"zlib": True} for v in ds.data_vars})
    print(
        f"{args.dest.name}: {nrow} x {ncol} cells; geometric mean K "
        f"{10.0 ** upper.mean():.1f} m/d (upper), {10.0 ** lower.mean():.1f} m/d "
        f"(lower, seed {lower_seed}); clay in {clay.mean():.0%} of the area"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
