#!/usr/bin/env python
"""Add the aquifer, land surface, lake, and seepage drains to the structured synthetic-valley models.

The hydraulic conductivity, layer bottoms, and clay come from the aquifer
dataset (scripts/build_k_fields.py), upscaled to the structured cells. The top
of each cell is the mean land surface elevation over the cell, from the
15.24 m raster described in scripts/sv_surface.py, and layer 1 is convertible,
so its saturated thickness follows the water table.

In the base model the lake is a set of layer 1 cells with a very high
hydraulic conductivity, whose top is the lake surface at its highest level;
evapotranspiration and recharge at the lake rate are applied to them. The
recharge on the land is the advanced model's infiltration minus its potential
evapotranspiration, scaled (see BASE_RECHARGE_SCALE).

In the advanced model the lake sits on top of the aquifer and leaks through its
bed to the layer 1 cell beneath it. A table gives the lake volume and area at
each lake level. There are no unsaturated zone (UZF) cells under the lake;
recharge and evapotranspiration at the land rates are applied to the lake bed
instead, and stop where the lake covers it. The infiltration is
INFILTRATION_FACTOR times the precipitation, and the runoff of each UZF cell is
sent to where it drains over the land surface: the lake or a stream reach.

In both models, groundwater that reaches the land surface away from the lake
and the stream is removed by seepage drains; in the advanced model that water
goes where the runoff of the cell goes. Both models start from their own
steady-state heads. The models are changed in place. Run inside the pixi
environment, e.g.

    python scripts/update_structured_models.py
"""

import argparse
import pathlib as pl
import shutil

import flopy
import numpy as np
import pandas as pd
import xarray as xr
from scipy.ndimage import distance_transform_edt
from sv_surface import (
    AQUIFER,
    AQUIFER_SY,
    BASE_RECHARGE_SCALE,
    COAST,
    DATA_ROOT,
    INFILTRATION_FACTOR,
    LAKE,
    LAKE_EXTENT,
    LAKE_K,
    LAKE_K33,
    LAKE_SY,
    Surface,
    drain_package,
    drain_rows,
    lake_package,
    mover_records,
    start_from_steady_state,
)

KINDS = ("base", "advanced")
FREQUENCIES = ("annual", "monthly")
CHANGED = (
    "dis",
    "npf",
    "ic",
    "rch",
    "evt",
    "lak",
    "laktab",
    "uzf",
    "mvr",
    "drn",
    "sfr",
    "sto",
    "maw",
)
# m, the head-change criterion of the advanced models' linear solver; it is
# tight enough that the runoff and seepage the Water Mover sends to a short
# stream reach stop changing from one solver iteration to the next, which lets
# the steady-state solution converge
ADVANCED_INNER_DVCLOSE = 3.048e-9
# the lake and runoff input the advanced-packages notebooks build the advanced
# model from, taken from the annual advanced model
LAND_SURFACE = DATA_ROOT / "data/synthetic_valley_land_surface.nc"
# runoff_to values for runoff that goes to the lake or leaves at the coast; a
# value of 0 or more is the stream reach (numbered from 0)
TO_LAKE, TO_COAST = -1, -2
# the precipitation of each stress period, by temporal discretization
TEMPORAL = DATA_ROOT / "data/temporal_data_{}.parquet"
# the lines that add the drains, and the advanced models' lake-bed recharge and
# evapotranspiration, to the model name file, which is otherwise left as it is
DRN_ENTRY = "  drn6  sv.drn  drn-1"
LAKE_BED_ENTRIES = ("  rch6  sv.rch  rch-lake", "  evt6  sv.evt  evt-lake")


def aquifer_storage(sto, nrow, ncol):
    """Storage of the aquifer: convertibility, specific storage, and specific yield.

    Layer 1 is convertible, with a specific yield of AQUIFER_SY. Its specific
    storage in the base model's lake cells, which have none, is replaced by
    that of the nearest aquifer cell.
    """
    iconvert = dis_layers(sto.iconvert.array)
    ss = dis_layers(sto.ss.array)
    sy = dis_layers(sto.sy.array)
    lake = (ss[0] <= 0.0).reshape(nrow, ncol)
    if lake.any():
        _, (ii, jj) = distance_transform_edt(lake, return_indices=True)
        ss[0] = ss[0].reshape(nrow, ncol)[ii, jj].ravel()
    iconvert[0] = 1
    sy[0] = AQUIFER_SY
    return iconvert, ss, sy


def blocks(arr, nrow, ncol):
    """(..., cell, member) array of the fine cells in each of nrow by ncol
    coarse cells, from a (..., y, x) array of the fine grid."""
    lead = arr.shape[:-2]
    f = arr.shape[-2] // nrow
    arr = arr.reshape(*lead, nrow, f, ncol, f).swapaxes(-3, -2)
    return arr.reshape(*lead, nrow * ncol, f * f)


def upscaled_aquifer(nrow, ncol):
    """Hydraulic conductivity, layer bottoms, idomain, and clay of the structured
    cells, each a block of cells of the aquifer dataset.

    K is the geometric mean of the block and each bottom its mean. A cell has
    clay where most of its block does, with the mean thickness and the geometric
    mean vertical K of that clay; elsewhere layer 3 passes water straight
    between layers 2 and 4.
    """
    aquifer = xr.open_dataset(AQUIFER)
    nlay = aquifer["layer"].size
    f = aquifer["y"].size // nrow
    ncell = nrow * ncol
    log_k = blocks(np.log10(aquifer["k"].values), nrow, ncol)
    bottom = blocks(aquifer["botm"].values, nrow, ncol)
    in_clay = blocks(aquifer["clay"].values, nrow, ncol) == 1
    k = 10.0 ** log_k.mean(axis=-1)
    botm = bottom.mean(axis=-1)
    idomain = np.ones((nlay, ncell), dtype=int)
    clay = in_clay.sum(axis=-1) > 0.5 * f * f
    for n in range(ncell):
        c = in_clay[n]
        if clay[n]:
            k[2, n] = 10.0 ** log_k[2, n, c].mean()
            botm[2, n] = botm[1, n] - (bottom[1, n, c] - bottom[2, n, c]).mean()
        else:
            k[2, n] = k[3, n]
            botm[2, n] = botm[1, n]
            idomain[2, n] = -1
    thickness = -np.diff(botm, axis=0)
    if (thickness[[0, 2, 3]] <= 0.0).any() or (thickness[1][clay] <= 0.0).any():
        raise ValueError("an upscaled layer has no thickness")
    return k, botm, idomain, clay


def precipitation(frequency):
    """The precipitation (m/d) of each stress period."""
    df = pd.read_parquet(str(TEMPORAL).format(frequency))
    return df["precipitation (m/d)"].to_numpy()


def add_nam_entries(ws, entries):
    """Add package lines to the model name file, if they are not there."""
    nam = ws / "sv.nam"
    text = nam.read_text()
    for entry in entries:
        if entry not in text:
            text = text.replace("END packages", f"{entry}\nEND packages", 1)
    nam.write_text(text)


def uniform_rows(data, fields):
    """The value of each field in each stress period, for input that is the same
    in every cell; returns {period: {field: value}}.
    """
    values = {}
    for kper, d in data.items():
        values[kper] = {}
        for f in fields:
            # FloPy may read a value that could name a time series as text
            u = np.unique(d[f].astype(float))
            if u.size != 1:
                raise ValueError(f"{f} varies between cells in period {kper + 1}")
            values[kper][f] = float(u[0])
    return values


def update(kind, ws, surface, advanced_ws, frequency):
    """Change one model in place; ``advanced_ws`` is the advanced model whose
    infiltration and evapotranspiration set a base model's recharge.
    """
    sim = flopy.mf6.MFSimulation.load(sim_ws=ws, verbosity_level=0, write_headers=False)
    sim.simulation_data.float_precision = 12
    sim.simulation_data.float_characters = 20
    gwf = sim.get_model()
    dis = gwf.dis
    nlay, nrow, ncol = dis.nlay.data, dis.nrow.data, dis.ncol.data
    members = surface.members(gwf.modelgrid)
    top, lake, bed = surface.cells(members)

    k_model = dis_layers(gwf.npf.k.array)
    k33 = dis_layers(gwf.npf.k33.array)
    k33[0] = float(np.median(k33[0][k_model[0] < 0.1 * LAKE_K]))
    clay_model = dis_layers(dis.idomain.array)[2] > 0
    k, botm, idomain, clay = upscaled_aquifer(nrow, ncol)
    icelltype = np.zeros((nlay, nrow * ncol), dtype=int)
    icelltype[0] = 1
    iconvert, ss, sy = aquifer_storage(gwf.sto, nrow, ncol)
    # layer 3 takes the properties the model has in its clay where there is clay
    # and those of its pass-through cells elsewhere
    for arr in (k33, iconvert, ss, sy):
        arr[2] = np.where(clay, arr[2][clay_model][0], arr[2][~clay_model][0])

    if kind == "base":
        top[lake] = LAKE_EXTENT
        k[0, lake], k33[0, lake] = LAKE_K, LAKE_K33
        # the lake cells are treated as always saturated; with their very high
        # hydraulic conductivity, letting their saturated thickness follow the
        # head makes the steady-state solution fail to converge
        icelltype[0, lake] = 0
        # the lake cells store water as open water does, with no compressibility
        sy[0, lake], ss[0, lake] = LAKE_SY, 0.0
        note = base_boundaries(gwf, lake, ncol, advanced_ws)
        stream = [
            i * ncol + j for _, i, j in gwf.riv.stress_period_data.get_data(0)["cellid"]
        ]
        uzf_records, outlet = [], None
    else:
        # the lake sits on the aquifer; the top of the layer 1 cell under it is
        # the lake bed, which is above the bottom of layer 1 everywhere
        top[lake] = bed[lake]
        note, uzf_records, outlet = advanced_boundaries(
            gwf, surface, members, lake, top, ncol, precipitation(frequency)
        )
        add_nam_entries(ws, LAKE_BED_ENTRIES)
        well_screens(gwf.maw, top, botm, ncol)
        stream = [i * ncol + j for _, i, j in gwf.sfr.packagedata.array["cellid"]]

    # seepage drains on the land cells, away from the lake and the stream
    land = ~lake
    land[stream] = False
    cells = np.nonzero(land)[0]
    area = gwf.modelgrid.area
    rows = drain_rows(
        [(0, n // ncol, n % ncol) for n in cells],
        top[cells],
        botm[0][cells],
        (k[0] * k33[0])[cells],
        area[cells],
    )
    if gwf.get_package("drn-1") is not None:
        gwf.remove_package("drn-1")
    drain_package(gwf, rows, mover=kind == "advanced")
    add_nam_entries(ws, (DRN_ENTRY,))
    note += f"; {len(rows)} drains"
    if kind == "advanced":
        drn_records = [
            ("drn-1", *r) for r in mover_records(cells, outlet, "FACTOR", 1.0)
        ]
        gwf.mvr.packages = [["uzf-1"], ["lak-1"], ["sfr-1"], ["drn-1"]]
        gwf.mvr.maxpackages = 4
        gwf.mvr.perioddata = {0: uzf_records + drn_records}
        gwf.mvr.maxmvr = len(uzf_records) + len(drn_records)
        note += f", {len(drn_records)} moved to the lake or the stream"

    shape = (nlay, nrow, ncol)
    dis.top = top.reshape(nrow, ncol)
    dis.botm = botm.reshape(shape)
    dis.idomain = idomain.reshape(shape)
    gwf.npf.k = k.reshape(shape)
    gwf.npf.k33 = k33.reshape(shape)
    gwf.npf.icelltype = icelltype.reshape(shape)
    gwf.sto.iconvert = iconvert.reshape(shape)
    gwf.sto.ss = ss.reshape(shape)
    gwf.sto.sy = sy.reshape(shape)
    # write only the input files that change, so the others are left as they are
    for package in gwf.packagelist:
        if package.package_type in CHANGED:
            package.write()
    if kind == "advanced":
        ims = sim.get_package("ims")
        ims.inner_dvclose = ADVANCED_INNER_DVCLOSE
        ims.write()
    note += "; " + start_from_steady_state(ws)
    print(f"{ws.name}: {lake.sum()} lake cells; {note}")


def well_screens(maw, top, botm, ncol):
    """Put the multi-aquifer well screens on the layers they connect to.

    The wells use the THIEM equation, for which MODFLOW 6 takes the screen of
    each connection to be its cell and resets a well bottom above the bottom of
    the deepest cell to that bottom; the input is made to say the same.
    """
    cd = maw.connectiondata.array.copy()
    pdata = maw.packagedata.array.copy()
    for r in cd:
        k, i, j = r["cellid"]
        n = i * ncol + j
        r["scrn_top"] = top[n] if k == 0 else botm[k - 1, n]
        r["scrn_bot"] = botm[k, n]
    for r in pdata:
        r["bottom"] = cd["scrn_bot"][cd["ifno"] == r["ifno"]].min()
    maw.connectiondata = cd
    maw.packagedata = pdata


def dis_layers(arr):
    """A copy of a (layer, row, column) array with the cells of each layer in one row."""
    return arr.reshape(arr.shape[0], -1).copy()


def base_boundaries(gwf, lake, ncol, advanced_ws):
    """Recharge on the lake and land cells and evaporation on the lake cells."""
    # the lake recharge is the rainfall; the land recharge is the advanced
    # model's infiltration minus its potential evapotranspiration, scaled
    uzf = (
        flopy.mf6.MFSimulation.load(
            sim_ws=advanced_ws,
            verbosity_level=0,
            load_only=["uzf"],
        )
        .get_model()
        .uzf
    )
    rates = uniform_rows(uzf.perioddata.get_data(), ("finf", "pet"))
    rch = gwf.get_package("rch")
    data = rch.stress_period_data.get_data()
    values = {
        kper: {
            "lake": d["recharge"][d["boundname"] == "lake"][0],
            "land": BASE_RECHARGE_SCALE * (rates[kper]["finf"] - rates[kper]["pet"]),
        }
        for kper, d in data.items()
    }
    spd = {}
    for kper, d in data.items():
        d = d.copy()
        for r in d:
            _, i, j = r["cellid"]
            zone = "lake" if lake[i * ncol + j] else "land"
            r["boundname"] = zone
            r["recharge"] = values[kper][zone]
        spd[kper] = d
    rch.stress_period_data = spd

    evt = gwf.get_package("evt")
    data = evt.stress_period_data.get_data()
    fields = data[0].dtype.names[1:]
    values = uniform_rows(data, fields)
    cells = [(0, n // ncol, n % ncol) for n in np.nonzero(lake)[0]]
    evt.stress_period_data = {
        kper: [(c, *(v[f] for f in fields)) for c in cells]
        for kper, v in values.items()
    }
    evt.maxbound = len(cells)
    return f"{len(cells)} EVT cells"


def advanced_boundaries(gwf, surface, members, lake, top, ncol, rain):
    """Stream gradient, and lake, unsaturated zone, lake-bed, and Water Mover
    input for the lake on the aquifer; ``rain`` is the precipitation of each
    stress period."""
    # the slope of each stream reach: the fall of the streambed to the next reach
    # over the reach length (the last reach takes the fall above it)
    sfr = gwf.sfr.packagedata.array.copy()
    fall = -np.diff(sfr["rtp"].astype(float))
    fall = np.append(fall, fall[-1])
    sfr["rgrd"] = fall / sfr["rlen"].astype(float)
    gwf.sfr.packagedata = sfr

    lak_s = gwf.lak
    bedleak = float(lak_s.connectiondata.array["bedleak"][0])
    pdata = lak_s.packagedata.array[0]
    perioddata = dict(lak_s.perioddata.get_data().items())
    gwf.remove_package("lak-1")
    nodes = np.nonzero(lake)[0]
    connections = [((0, n // ncol, n % ncol), bedleak) for n in nodes]
    lake_package(
        gwf,
        connections,
        float(pdata["strt"]),
        pdata["boundname"],
        perioddata,
        surface.stage_table(),
    )
    strt = dis_layers(gwf.ic.strt.array)
    strt[0, lake] = pdata["strt"]
    gwf.ic.strt = strt.reshape(gwf.ic.strt.array.shape)

    # an unsaturated zone (UZF) cell on every land cell, with the properties of
    # the UZF cell that was there, or of the nearest one
    uzf = gwf.uzf
    uz_s = uzf.packagedata.array
    uz_node = np.array([i * ncol + j for _, i, j in uz_s["cellid"]])
    land = np.nonzero(~lake)[0]
    row, col = land // ncol, land % ncol
    nearest = [
        int(np.argmin((uz_node // ncol - i) ** 2 + (uz_node % ncol - j) ** 2))
        for i, j in zip(row, col, strict=True)
    ]
    packagedata = []
    for n, (node, m) in enumerate(zip(land, nearest, strict=True)):
        r = uz_s[m]
        # no UZF cell below this one (-1, written to the file as 0)
        packagedata.append(
            (
                n,
                (0, node // ncol, node % ncol),
                r["landflag"],
                -1,
                r["surfdep"],
                r["vks"],
                r["thtr"],
                r["thts"],
                r["thti"],
                r["eps"],
            )
        )
    fields = ("finf", "pet", "extdp", "extwc", "ha", "hroot", "rootact")
    values = uniform_rows(uzf.perioddata.get_data(), fields)
    for kper, v in values.items():
        v["finf"] = INFILTRATION_FACTOR * float(rain[kper])
    uzf.packagedata = packagedata
    uzf.nuzfcells = len(packagedata)
    uzf.perioddata = {
        kper: [(n, *(v[f] for f in fields)) for n in range(len(land))]
        for kper, v in values.items()
    }

    # recharge at the rate of the land infiltration and evapotranspiration at the
    # land rate on the cells under the lake; they stop where the lake covers a
    # cell and start again where it uncovers one
    cells = [(0, n // ncol, n % ncol) for n in nodes]
    for pname in ("rch-lake", "evt-lake"):
        if gwf.get_package(pname) is not None:
            gwf.remove_package(pname)
    flopy.mf6.ModflowGwfrch(
        gwf,
        pname="rch-lake",
        filename="sv.rch",
        boundnames=True,
        maxbound=len(cells),
        stress_period_data={
            kper: [(c, v["finf"], "lake-bed") for c in cells]
            for kper, v in values.items()
        },
    )
    # no boundnames, which FloPy 3.11 cannot read back in an EVT file
    flopy.mf6.ModflowGwfevt(
        gwf,
        pname="evt-lake",
        filename="sv.evt",
        maxbound=len(cells),
        stress_period_data={
            kper: [
                (c, top[n], v["pet"], v["extdp"])
                for c, n in zip(cells, nodes, strict=True)
            ]
            for kper, v in values.items()
        },
    )

    # send each cell's runoff to where it drains over the land surface
    reaches = {}
    for r in gwf.sfr.packagedata.array:
        _, i, j = r["cellid"]
        reaches[i * ncol + j] = int(r["ifno"])
    # the layer 1 cells of the coastal boundary, in the coastal models
    ghb = gwf.get_package("ghb")
    cellids = [] if ghb is None else ghb.stress_period_data.get_data(0)["cellid"]
    coast = [i * ncol + j for k, i, j in cellids if k == 0]
    outlet = surface.runoff_outlets(members, lake, reaches, coast)
    first = gwf.mvr.perioddata.get_data(0)[0]
    records = mover_records(land, outlet, first["mvrtype"], float(first["value"]))
    to_lake = sum(r[1] == LAKE for r in records)
    to_coast = sum(outlet[n][0] == COAST for n in land)
    note = (
        f"{len(cells)} lake-bed RCH and EVT cells; {len(land)} UZF cells; runoff "
        f"from {to_lake} to the lake, {len(records) - to_lake} to the stream, "
        f"{to_coast} to the coast"
    )
    return note, [("uzf-1", *r) for r in records], outlet


def write_land_surface(ws, dest=LAND_SURFACE):
    """Write the lake and runoff input of an advanced model on its grid.

    The base model has none of it: its lake cells have the lake's hydraulic
    conductivity, its runoff is not simulated, and its top is the lake surface.
    """
    sim = flopy.mf6.MFSimulation.load(sim_ws=ws, verbosity_level=0)
    gwf = sim.get_model()
    dis = gwf.dis
    nrow, ncol = dis.nrow.data, dis.ncol.data
    lake = np.zeros((nrow, ncol), dtype=np.int8)
    layer = np.zeros((nrow, ncol), dtype=np.int8)
    for _, _, cellid, *_ in gwf.lak.connectiondata.array:
        k, i, j = cellid
        lake[i, j] = 1
        layer[i, j] = k + 1
    runoff_to = np.full((nrow, ncol), TO_COAST, dtype=np.int16)
    runoff_to[lake == 1] = TO_LAKE
    uzf_cell = {int(r["ifno"]): r["cellid"] for r in gwf.uzf.packagedata.array}
    for r in gwf.mvr.perioddata.get_data(0):
        if r["pname1"] != "uzf-1":
            continue
        _, i, j = uzf_cell[int(r["id1"])]
        runoff_to[i, j] = TO_LAKE if r["pname2"] == LAKE else int(r["id2"])
    # the rows of the lake table file: level, volume, and area
    lines = (ws / "sv.lak.tab").read_text().splitlines()
    table = np.loadtxt(
        [s for s in lines if s.split() and s.split()[0][0] in "-0123456789"]
    )
    top = dis.top.array
    ds = xr.Dataset(
        {
            "lake": (("row", "column"), lake),
            "lake_bed": (("row", "column"), np.where(lake == 1, top, np.nan)),
            "lake_layer": (("row", "column"), layer),
            "aquifer_k": (("row", "column"), gwf.npf.k.array[0]),
            "aquifer_k33": (("row", "column"), gwf.npf.k33.array[0]),
            "aquifer_ss": (("row", "column"), gwf.sto.ss.array[0]),
            "aquifer_sy": (("row", "column"), gwf.sto.sy.array[0]),
            "runoff_to": (("row", "column"), runoff_to),
            "stage": ("level", table[:, 0]),
            "volume": ("level", table[:, 1]),
            "area": ("level", table[:, 2]),
        },
        coords={"row": np.arange(nrow), "column": np.arange(ncol)},
    )
    notes = {
        "lake": "1 where the lake covers the cell when it is at its largest",
        "lake_bed": "m, the top of the cell under the lake",
        "lake_layer": "the layer the lake leaks to",
        "aquifer_k": "m/d, layer 1 horizontal hydraulic conductivity of the aquifer",
        "aquifer_k33": "layer 1 ratio of vertical to horizontal hydraulic conductivity",
        "aquifer_ss": "1/m, layer 1 specific storage of the aquifer",
        "aquifer_sy": "layer 1 specific yield of the aquifer",
        "runoff_to": "where runoff goes: the stream reach (from 0), -1 the lake, -2 the coast",
        "stage": "m, lake level",
        "volume": "m3, lake volume at that level",
        "area": "m2, lake surface area at that level",
    }
    for name, note in notes.items():
        ds[name].attrs["description"] = note
    ds.attrs["source"] = f"{ws.name}, written by scripts/update_structured_models.py"
    ds.to_netcdf(dest, encoding={v: {"zlib": True} for v in ds.data_vars})
    print(f"{dest.name}: {lake.sum()} lake cells, {len(table)} lake levels")


def model_ws(kind, frequency, variant=None):
    """The data folder of one structured model."""
    stem = "-".join(["synthetic-valley"] + ([variant] if variant else []))
    return DATA_ROOT / f"{stem}-{kind}-{frequency}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--kind", choices=KINDS, nargs="+", default=list(KINDS))
    parser.add_argument(
        "--frequency", choices=FREQUENCIES, nargs="+", default=list(FREQUENCIES)
    )
    parser.add_argument(
        "--dest",
        type=pl.Path,
        default=None,
        help="directory to copy the models to and change there (default: in place)",
    )
    args = parser.parse_args(argv)
    surface = Surface()
    # the advanced models first, since the base models take their recharge from
    # the advanced models' infiltration
    for frequency in args.frequency:
        for kind in sorted(args.kind):
            ws = model_ws(kind, frequency)
            advanced_ws = model_ws("advanced", frequency)
            if args.dest is not None:
                dest = args.dest / ws.name
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(ws, dest)
                ws = dest
            update(kind, ws, surface, advanced_ws, frequency)
    if "advanced" in args.kind and "annual" in args.frequency and args.dest is None:
        write_land_surface(model_ws("advanced", "annual"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
