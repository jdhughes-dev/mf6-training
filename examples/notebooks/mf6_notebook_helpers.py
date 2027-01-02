"""Shared helper functions for the example notebooks.

Keeping this boilerplate in one place lets each notebook import what it needs
instead of repeating the same setup cells. Add other generic, notebook-agnostic
helpers here as more notebooks need them.
"""

import os
import pathlib as pl
import platform

import traitlets
from ipywidgets import Checkbox, HBox, Label, Layout

# Time conversions. MODFLOW has no built-in units, but these notebooks run in
# seconds, so multiply or divide by these to report or interpret a model
# duration in the more familiar days or years.
seconds_per_day = 60 * 60 * 24
seconds_per_year = seconds_per_day * 365.25

# Display units. The synthetic-valley models are in meters and days; set the
# environment variable MF6_TRAINING_UNITS to "feet" (for example in the
# [activation.env] table of pixi.toml) to show their results in feet instead.
# Each kind of quantity is (factor and label in meters, factor and label in
# feet), where the factor converts a value in meters and days.
DISPLAY_UNITS = os.environ.get("MF6_TRAINING_UNITS", "meters").strip().lower()
if DISPLAY_UNITS not in ("meters", "feet"):
    raise ValueError(f'MF6_TRAINING_UNITS is "{DISPLAY_UNITS}"; use "meters" or "feet"')
FT = 0.3048  # m per foot
_UNITS = {
    "length": ((1.0, "m"), (1.0 / FT, "ft")),
    "area": ((1.0, "m$^2$"), (FT**-2, "ft$^2$")),
    "volume": ((1.0, "m$^3$"), (FT**-3, "ft$^3$")),
    "rate": ((1.0, "m/d"), (1.0 / FT, "ft/d")),
    "flow": ((1.0, "m$^3$/d"), (FT**-3, "ft$^3$/d")),
    "conductance": ((1.0, "m$^2$/d"), (FT**-2, "ft$^2$/d")),
    # stream flow, given in m3/d, shown per second
    "streamflow": ((1.0 / 86400.0, "m$^3$/s"), (FT**-3 / 86400.0, "ft$^3$/s")),
}


def to_display(value, kind="length"):
    """A value in meters and days, in the display units (MF6_TRAINING_UNITS)."""
    factor = _UNITS[kind][DISPLAY_UNITS == "feet"][0]
    return value * factor


def unit(kind="length", plain=False):
    """The display-unit label of a kind of quantity, e.g. "m" or "ft$^3$/d";
    ``plain`` drops the Matplotlib markup ("ft3/d") for printed text."""
    label = _UNITS[kind][DISPLAY_UNITS == "feet"][1]
    return label.replace("$^", "").replace("$", "") if plain else label


def length_name():
    """The display length unit spelled out, for labels like "x, in meters"."""
    return DISPLAY_UNITS


def display_ticks(axis, nbins=6):
    """Put an axis drawn in meters on round values of the display units."""
    from matplotlib.ticker import MaxNLocator

    lo, hi = sorted(axis.get_view_interval())
    scale = to_display(1.0)
    ticks = MaxNLocator(nbins).tick_values(lo * scale, hi * scale)
    ticks = ticks[(ticks >= lo * scale - 1e-9) & (ticks <= hi * scale + 1e-9)]
    axis.set_ticks(ticks / scale, labels=[f"{t:,g}" for t in ticks])


def label_map_axes(ax, xlabel=True, ylabel=True):
    """Number and label the axes of a map drawn in meters in the display units."""
    display_ticks(ax.xaxis)
    display_ticks(ax.yaxis)
    if xlabel:
        ax.set_xlabel(f"x, in {length_name()}")
    if ylabel:
        ax.set_ylabel(f"y, in {length_name()}")


def find_in_env(filename, env_path=None):
    """Return the path to ``filename`` inside the active pixi/conda environment.

    Checks the usual bin/lib locations first, then falls back to a recursive
    search (meson installs the Linux ``.so`` under a multiarch subdirectory such
    as ``lib/x86_64-linux-gnu`` that a fixed list would miss).

    Parameters
    ----------
    filename : str
        File to locate, e.g. ``"mf6"`` or ``"libmf6.dll"``.
    env_path : path-like, optional
        Environment prefix to search; defaults to ``$CONDA_PREFIX``.

    Returns
    -------
    pathlib.Path
    """
    if env_path is None:
        prefix = os.environ.get("CONDA_PREFIX", None)
        assert prefix is not None, "Notebook must be run from the pixi environment"
        env_path = pl.Path(prefix)
    env_path = pl.Path(env_path)

    # get_mf6.py installs mf6 into different subdirectories depending on platform
    # (bin on Windows; bin plus lib on Unix).
    search_dirs = ["bin", "lib", "Scripts", "Library/bin"]
    for d in search_dirs:
        candidate = env_path / d / filename
        if candidate.is_file():
            return candidate
    matches = sorted(env_path.rglob(filename))
    if matches:
        return matches[0]
    raise FileNotFoundError(
        f"Could not find {filename} under {env_path} "
        f"(looked in {', '.join(search_dirs)} and recursively)"
    )


def find_mf6_libraries(env_path=None):
    """Locate the MODFLOW 6 shared library and executable in the active env.

    The API drives MODFLOW 6 through its compiled shared library (``libmf6``),
    not the ``mf6`` command-line executable, so both are returned. The file
    extensions differ by platform (``.so`` on Linux, ``.dylib`` on macOS,
    ``.dll`` on Windows).

    Returns
    -------
    (lib_name, mf6_exe) : tuple of pathlib.Path
        Paths to ``libmf6`` and ``mf6``.
    """
    system = platform.platform().lower()
    if "linux" in system:
        lib_ext, exe_ext = ".so", ""
    elif "darwin" in system or "macos" in system:
        lib_ext, exe_ext = ".dylib", ""
    else:
        lib_ext, exe_ext = ".dll", ".exe"

    mf6_exe = find_in_env(f"mf6{exe_ext}", env_path=env_path)
    # the library installed with mf6 first, then anywhere in the environment
    lib_name = mf6_exe.parent / f"libmf6{lib_ext}"
    if not lib_name.is_file():
        lib_name = find_in_env(f"libmf6{lib_ext}", env_path=env_path)
    return lib_name, mf6_exe


# ---------------------------------------------------------------------------
# Synthetic-valley advanced-packages notebooks
# ---------------------------------------------------------------------------
# The advanced-packages notebooks each add one advanced package (UZF, MAW, SFR,
# LAK, MVR) to a single shared model under models/. The helpers below let every
# notebook find-or-create that model the same way and check package
# dependencies, so the notebooks can be run independently and in any order
# (subject to the dependencies enforced by require_packages).


def synthetic_valley_workspaces(sample_frequency, name="sv", *, variant=None):
    """(base_ws, advanced_ws) paths for the selected sample frequency.

    ``variant`` selects a variant of the valley, e.g. "coastal" for the models
    carrying the sea-level general-head boundary; None is the valley the
    advanced-packages notebooks build.
    """
    stem = "-".join(["synthetic-valley"] + ([variant] if variant else []))
    base_ws = pl.Path(f"../data/synthetic-valley/{stem}-base-{sample_frequency}")
    advanced_ws = pl.Path(f"models/{stem}-advanced-{sample_frequency}")
    return base_ws, advanced_ws


def load_or_create_advanced_model(sample_frequency, name="sv", *, variant=None):
    """Return the advanced-packages simulation for the selected frequency.

    If the advanced model already exists under models/ (i.e. an earlier notebook
    created it), load and return it so this notebook adds to the packages built
    earlier. Otherwise load the calibrated base model from ../data, repoint it at
    the models/ workspace, and write it there - creating the base model in
    models/ - before returning it.
    """
    import flopy

    base_ws, advanced_ws = synthetic_valley_workspaces(
        sample_frequency, name, variant=variant
    )
    if (advanced_ws / "mfsim.nam").is_file():
        sim = flopy.mf6.MFSimulation.load(
            sim_name=name,
            sim_ws=advanced_ws,
            write_headers=False,
            verbosity_level=0,
        )
    else:
        sim = flopy.mf6.MFSimulation.load(
            sim_name=name,
            sim_ws=base_ws,
            write_headers=False,
            verbosity_level=0,
        )
        sim.set_sim_path(advanced_ws)
        sim.write_simulation(silent=True)
    return sim


def drop_packages(gwf, *names):
    """Remove packages from a model by name if they are present (idempotent)."""
    for n in names:
        if gwf.get_package(n) is not None:
            gwf.remove_package(n)


def require_packages(gwf, required, feature):
    """Raise if any required package is missing from the advanced model.

    Used to enforce build-order dependencies, e.g. the MVR notebook requires the
    UZF, LAK, and SFR packages to have been built first.
    """
    missing = [p for p in required if gwf.get_package(p) is None]
    if missing:
        raise RuntimeError(
            f"The {feature} package requires {', '.join(required)}, but "
            f"{', '.join(missing)} not found in the advanced model. Build the "
            f"missing package(s) first (run the matching mf6-adv-* "
            f"notebook) so models/ contains them, then re-run this notebook."
        )


def load_temporal_data(sample_frequency):
    """Time-varying forcing (precip, ET, pumping) for the selected frequency."""
    import pandas as pd

    path = pl.Path(
        f"../data/synthetic-valley/data/temporal_data_{sample_frequency}.parquet"
    )
    return pd.read_parquet(path)


def load_land_surface():
    """The lake and runoff input of the advanced model, on the structured grid.

    An xarray Dataset with the lake cells (``lake``), the lake bed
    (``lake_bed``, m), the layer the lake leaks to (``lake_layer``), layer 1
    aquifer hydraulic conductivity under the lake (``aquifer_k``, m/d, and the
    ratio ``aquifer_k33``), where each cell's runoff goes (``runoff_to``: a stream
    reach numbered from 0, or -1 for the lake), and the lake volume and area at
    each lake level (``stage``, ``volume``, ``area``). It comes from
    examples/data/synthetic-valley/data/synthetic_valley_land_surface.nc.
    """
    import xarray as xa

    path = pl.Path("../data/synthetic-valley/data/synthetic_valley_land_surface.nc")
    return xa.open_dataset(path)


def load_truth():
    """The true heads and observed series of the valley.

    An xarray Dataset from the truth model, the advanced model on a regular grid
    of 50.8 m cells (examples/data/synthetic-valley/data/synthetic_valley_truth.nc):
    heads in every cell at the end of each stress period, the layer elevations
    and hydraulic conductivity, the observed series (``obs_<name>``) on the same
    times, and the hydraulic conductivity, layer bottoms, and heads on the
    structured grid (``*_structured``).
    """
    import xarray as xa

    path = pl.Path("../data/synthetic-valley/data/synthetic_valley_truth.nc")
    return xa.open_dataset(path)


# ---------------------------------------------------------------------------
# Synthetic-valley coastal boundary
# ---------------------------------------------------------------------------
# The valley drains south, and the coastal variants put a general-head boundary
# (GHB) at sea level along that edge. The builder below is shared by
# scripts/build_coastal_datasets.py and the coastal notebooks so the datasets
# and the notebooks cannot drift apart.
#
# The boundary head depends on whether density is simulated. With the Buoyancy
# (BUY) package active, MODFLOW 6 solves in hydraulic head and a hydrostatic
# seawater column with its surface at sea level has that head at every depth, so
# the head is sea level and BUY converts it using the ELEVATION auxiliary. In a
# constant-density model there is no such conversion, and the weight of the
# seawater column has to be put in by hand as an equivalent freshwater head,
# which rises with depth and resists freshwater outflow at the bottom of the
# aquifer. The CONCENTRATION auxiliary is inert until BUY is active.

SEAWATER_CONCENTRATION = 35.0  # kg/m3, the concentration BUY gets its density from
FRESHWATER_DENSITY = 1000.0  # kg/m3
DENSITY_SLOPE = 0.7  # kg/m3 per unit concentration, so seawater is 1024.5
# m (2,500 ft), the distance from the center of a coastal cell to the
# freshwater-saltwater interface, which lies offshore, so fresh groundwater
# travels five cells before it meets the sea; the coast's conductance is a tenth
# of the cell's own across its outer face
COAST_FLOW_LENGTH = 762.0


def coastal_ghb_data(
    gwf,
    row=None,
    skip_cols=(8,),
    sea_level=0.0,
    concentration=SEAWATER_CONCENTRATION,
    cond_mult=1.0,
    flow_length=COAST_FLOW_LENGTH,
    equivalent_freshwater=False,
):
    """(stress-period data, auxiliary names) for a sea-level GHB along one row.

    Every active cell in ``row`` gets a boundary, except the columns in
    ``skip_cols`` - the stream outlet keeps the only surface outflow there.
    Conductance is the hydraulic conductivity times the area of the outer face,
    divided by ``flow_length`` (half a cell when None), and scaled by
    ``cond_mult``.

    ``equivalent_freshwater`` raises the boundary head with depth to carry the
    weight of the seawater column, which is how a constant-density model
    represents a saltwater coast. Leave it False when BUY is active, or the
    density is counted twice.
    """
    import numpy as np

    dis = gwf.dis
    nlay, nrow, _ = dis.nlay.data, dis.nrow.data, dis.ncol.data
    if row is None:
        row = nrow - 1
    delr = np.atleast_1d(dis.delr.array)
    delc = np.atleast_1d(dis.delc.array)
    top = dis.top.array
    botm = dis.botm.array
    idomain = dis.idomain.array
    k11 = gwf.npf.k.array

    spd = []
    for k in range(nlay):
        for j in range(len(delr)):
            if j in skip_cols or idomain[k, row, j] <= 0:
                continue
            cell_top = top[row, j] if k == 0 else botm[k - 1, row, j]
            cell_bot = botm[k, row, j]
            thickness = cell_top - cell_bot
            # half a cell from the cell center to the face the sea is on
            length = 0.5 * delc[row] if flow_length is None else flow_length
            cond = cond_mult * k11[k, row, j] * delr[j] * thickness / length
            # the boundary acts over the submerged part of the face, which is
            # what BUY needs to convert the sea-level head to a density head
            elevation = 0.5 * (min(cell_top, sea_level) + cell_bot)
            bhead = sea_level
            if equivalent_freshwater:
                density_ratio = (
                    FRESHWATER_DENSITY + DENSITY_SLOPE * concentration
                ) / FRESHWATER_DENSITY
                bhead += (density_ratio - 1.0) * (sea_level - elevation)
            spd.append(
                (
                    (k, row, j),
                    bhead,
                    cond,
                    elevation,
                    concentration,
                    "coast",
                )
            )
    return spd, ["ELEVATION", "CONCENTRATION"]


# ---------------------------------------------------------------------------
# Generic grid / geometry helpers (shared by e.g. the parallel notebook)
# ---------------------------------------------------------------------------
def string2geom(geostring, conversion=None):
    """Convert a multi-line string of ``"x y"`` vertices to a list of (x, y) tuples."""
    multiplier = 1.0 if conversion is None else float(conversion)
    res = []
    for line in geostring.split("\n"):
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        res.append((float(parts[0]) * multiplier, float(parts[1]) * multiplier))
    return res


def set_structured_idomain(modelgrid, boundary):
    """Set a structured grid's idomain (in place) from a boundary polygon.

    Cells intersected by the polygon are marked active (idomain 1), all others
    inactive (0). ``boundary`` is a list of (x, y) vertices.
    """
    import numpy as np
    from flopy.utils.gridintersect import GridIntersect
    from shapely.geometry import Polygon

    if modelgrid.grid_type != "structured":
        raise ValueError(f"modelgrid must be 'structured' not '{modelgrid.grid_type}'")

    ix = GridIntersect(modelgrid, rtree=True)
    result = ix.intersect(Polygon(boundary), geo_dataframe=True)
    idx = np.array([coords for coords in result["cellids"]], dtype=int)
    nr = idx.shape[0]
    if idx.ndim == 1:
        idx = idx.reshape((nr, 1))
    idx = tuple(idx[:, i] for i in range(idx.shape[1]))
    idomain = np.zeros(modelgrid.shape[1:], dtype=int)
    idomain[idx] = 1
    modelgrid.idomain = idomain.reshape(modelgrid.shape)


def intersect_segments(modelgrid, segments):
    """Intersect line segments with a grid.

    Returns ``(GridIntersect, cellids, lengths)`` where ``cellids`` and
    ``lengths`` are the concatenated intersected cell ids and reach lengths for
    all segments. ``segments`` is a list of lists of (x, y) tuples.
    """
    import flopy
    from shapely.geometry import LineString

    ixs = flopy.utils.GridIntersect(
        modelgrid,
    )
    cellids = []
    lengths = []
    for sg in segments:
        v = ixs.intersect(LineString(sg), sort_by_cellid=True, geo_dataframe=True)
        cellids += v["cellids"].tolist()
        lengths += v["lengths"].tolist()
    return ixs, cellids, lengths


def cell_areas(modelgrid):
    """Return per-cell areas for a structured (2-D array) or vertex (1-D) grid."""
    import numpy as np
    from shapely.geometry import Polygon

    if modelgrid.grid_type == "structured":
        nrow, ncol = modelgrid.nrow, modelgrid.ncol
        areas = np.zeros((nrow, ncol), dtype=float)
        for r in range(nrow):
            for c in range(ncol):
                vertices = np.array(modelgrid.get_cell_vertices((r, c)))
                areas[r, c] = Polygon(vertices).area
    elif modelgrid.grid_type == "vertex":
        areas = np.zeros(modelgrid.ncpl, dtype=float)
        for idx in range(modelgrid.ncpl):
            vertices = np.array(modelgrid.get_cell_vertices(idx))
            areas[idx] = Polygon(vertices).area
    else:
        raise ValueError(
            f"modelgrid must be 'structured' or 'vertex' not {modelgrid.grid_type}"
        )
    return areas


def get_model_cell_count(model):
    """Return ``(ncells, nactive)`` for a MODFLOW 6 model."""
    import numpy as np

    modelgrid = model.modelgrid
    if modelgrid.grid_type == "structured":
        ncells = modelgrid.nlay * modelgrid.nrow * modelgrid.ncol
    elif modelgrid.grid_type == "vertex":
        ncells = modelgrid.nlay * modelgrid.ncpl
    else:
        raise ValueError(f"modelgrid grid type '{modelgrid.grid_type}' not supported")
    idomain = modelgrid.idomain
    nactive = ncells if idomain is None else int(np.count_nonzero(idomain == 1))
    return ncells, nactive


def get_simulation_cell_count(simulation):
    """Return ``(ncells, nactive)`` summed over all models in a simulation."""
    ncells = 0
    nactive = 0
    for model_name in simulation.model_names:
        i, j = get_model_cell_count(simulation.get_model(model_name))
        ncells += i
        nactive += j
    return ncells, nactive


def densify_geometry(line, step, keep_internal_nodes=True):
    """Return a list of (x, y) points along ``line`` spaced about ``step`` apart.

    Used to seed extra nodes along river geometries before triangulating. When
    ``keep_internal_nodes`` is True the original vertices are preserved.
    """
    import numpy as np
    import shapely.geometry

    xy = []
    if keep_internal_nodes:
        lines_strings = [
            shapely.geometry.LineString(line[i - 1 : i + 1])
            for i in range(1, len(line))
        ]
    else:
        lines_strings = [shapely.geometry.LineString(line)]

    for line_string in lines_strings:
        length_m = line_string.length
        for distance in np.arange(0, length_m + step, step):
            pt = line_string.interpolate(distance)
            if (pt.x, pt.y) not in xy:
                xy.append((pt.x, pt.y))
        if keep_internal_nodes:
            end = line_string.coords[-1]
            if end not in xy:
                xy.append(end)
    return xy


def set_idomain(grid, boundary):
    """Set a grid's idomain (in place) from a boundary polygon, structured OR vertex.

    Unlike ``set_structured_idomain`` this works for VertexGrid
    (quadtree/triangle/voronoi) as well as StructuredGrid - GridIntersect
    auto-detects the grid type. Cells intersected by the polygon are active (1),
    others 0.
    """
    import numpy as np
    from flopy.utils.gridintersect import GridIntersect
    from shapely.geometry import Polygon

    ix = GridIntersect(grid, rtree=True)
    result = ix.intersect(Polygon(boundary), geo_dataframe=True)
    idx = np.array([coords for coords in result["cellids"]], dtype=int)
    nr = idx.shape[0]
    if idx.ndim == 1:
        idx = idx.reshape((nr, 1))
    idx = tuple(idx[:, i] for i in range(idx.shape[1]))
    idomain = np.zeros(grid.shape[1:], dtype=int)
    idomain[idx] = 1
    grid.idomain = idomain.reshape(grid.shape)


# ---------------------------------------------------------------------------
# MODFLOW 6 API notebooks
# ---------------------------------------------------------------------------
def plot_convergence(fig, ax, history, max_ticks=25):
    """Redraw a live outer-iteration convergence plot from a solver-loop history.

    ``history`` is a list of ``(cumulative_iteration, abs_max_head_change,
    stress_period, time_step)`` tuples appended once per outer iteration by a
    manual API solver loop. Each time step is given an equal-width x-axis slot so
    the long initial steady-state solve does not crowd out the transient time
    steps, and the SP/TS labels are thinned to at most ``max_ticks``. Call this
    once per time step to animate convergence as the model runs.
    """
    import flopy
    import numpy as np
    from IPython.display import clear_output, display

    # ax.clear() resets the ticks from the current rcParams, so clear and redraw
    # inside the flopy style to keep its ticks on every frame
    with flopy.plot.styles.USGSPlot():
        ax.clear()
        if history:
            # group consecutive iterations into (stress period, time step) blocks
            blocks, b0 = [], 0
            for k in range(len(history)):
                if k == len(history) - 1 or history[k][2:] != history[k + 1][2:]:
                    blocks.append((b0, k))
                    b0 = k + 1

            # spread each block's iterations evenly within its unit-width slot so
            # every time step gets the same width regardless of iteration count
            xs, ys = [], []
            for bi, (i0, i1) in enumerate(blocks):
                n = i1 - i0 + 1
                for j, k in enumerate(range(i0, i1 + 1)):
                    xs.append(bi + (j + 0.5) / n if n > 1 else bi + 0.5)
                    yv = to_display(history[k][1])
                    # skip exact zeros on the log axis
                    ys.append(np.nan if yv == 0.0 else yv)
            ax.semilogy(
                xs, ys, marker="o", ms=4, lw=1.0, color="0.25", mfc="cyan", mec="0.25"
            )

            # thin the labels/separators so at most ~max_ticks are drawn
            stride = max(1, -(-len(blocks) // max_ticks))
            ticks, labels = [], []
            for bi, (i0, i1) in enumerate(blocks):
                if bi % stride == 0 or bi == len(blocks) - 1:
                    ticks.append(bi + 0.5)
                    labels.append(f"SP {history[i1][2]}\nTS {history[i1][3]}")
                    if bi > 0:
                        ax.axvline(bi, color="0.5", lw=0.5)
            ax.set_xticks(ticks)
            ax.set_xticklabels(labels)

        flopy.plot.styles.heading(
            ax=ax,
            heading="Outer iteration convergence",
        )
        flopy.plot.styles.xlabel(
            ax=ax,
            label="Stress period and time step",
        )
        flopy.plot.styles.ylabel(
            ax=ax,
            label=f"Maximum head change, in {length_name()}",
        )

    clear_output(wait=True)
    display(fig)


# ---------------------------------------------------------------------------
# flopy-intro GWF/GWT notebooks
# ---------------------------------------------------------------------------
def time_slider_view(make_fig, ntimes, value=None, description="Time index", dpi=200):
    """Drive a time-index slider that always shows exactly one figure, identically
    in VS Code and JupyterLab. Each frame is rendered to a PNG and pushed into a
    single ipywidgets.Image; assigning Image.value *replaces* the displayed frame
    in every frontend, so figures never stack. ``make_fig(time_index)`` must build
    and return a Matplotlib figure.
    """
    import io

    import matplotlib.pyplot as plt
    from IPython.display import display
    from ipywidgets import Image, IntSlider

    image = Image(format="png")
    # scale the rendered PNG to the notebook cell width so it is not clipped or
    # oversized (e.g. in VS Code) while preserving the figure aspect ratio
    image.layout.width = "100%"
    image.layout.height = "auto"
    slider = IntSlider(
        min=0,
        max=ntimes - 1,
        step=1,
        value=ntimes - 1 if value is None else value,
        description=description,
        continuous_update=False,
    )

    def update(*_):
        fig = make_fig(slider.value)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi)
        plt.close(fig)  # keep the inline backend from also emitting the figure
        image.value = buf.getvalue()

    slider.observe(update, names="value")
    display(slider, image)
    update()


def gwf_oc_expected_kstpkper(gwf, sim):
    """(kstp, kper) pairs (zero-based) the gwf OC is set to save, per record type."""
    nstp = sim.tdis.perioddata.array["nstp"]
    saverecord = gwf.oc.saverecord.get_data()  # {kper: recarray} or None

    expected = {}  # rtype -> set of (kstp, kper)
    current = {}  # rtype -> (ocsetting, ocsetting_data); forward-filled over periods
    for kper in range(nstp.size):
        rec = saverecord.get(kper) if saverecord else None
        if rec is not None:
            for rtype, setting, data in rec:
                current[rtype.lower()] = (setting.lower(), data)
        ns = int(nstp[kper])
        for rtype, (setting, data) in current.items():
            if setting == "all":
                ksteps = range(ns)
            elif setting == "first":
                ksteps = [0]
            elif setting == "last":
                ksteps = [ns - 1]
            elif setting == "frequency":
                freq = int(data[0])
                ksteps = [k for k in range(ns) if (k + 1) % freq == 0]
            elif setting == "steps":
                want = {int(s) for s in data}
                ksteps = [k for k in range(ns) if (k + 1) in want]
            else:
                ksteps = range(ns)
            expected.setdefault(rtype, set()).update((k, kper) for k in ksteps)
    return expected


def gwf_output_available(gwf, sim, ws):
    """True only if every output file the gwf OC writes exists and is complete.

    Lets a notebook skip ``sim.run_simulation()`` when the head and budget files
    already contain every time step the OC package is configured to save.
    """
    expected = gwf_oc_expected_kstpkper(gwf, sim)
    readers = {
        "head": (gwf.oc.head_filerecord.array, gwf.output.head),
        "budget": (gwf.oc.budget_filerecord.array, gwf.output.budget),
    }
    for rtype, want in expected.items():
        if not want:
            continue
        filerecord, reader = readers.get(rtype, (None, None))
        if reader is None or filerecord is None:
            return False
        # the output file must exist on disk
        if not (ws / filerecord[0][0]).is_file():
            return False
        # ...and contain every requested time step
        try:
            have = {(int(k), int(p)) for k, p in reader().get_kstpkper()}
        except Exception:
            return False
        if not want.issubset(have):
            return False
    return True


def require_gwf_output(
    gwf, ws, hint="run flopy-intro-gwt-a.ipynb to run the gwf model first"
):
    """Raise a clear error if the gwf head or budget output is missing or empty.

    Used by a downstream transport notebook that reads the flow model's saved
    heads and flows, to fail early (pointing back to the flow notebook) instead
    of deep inside the transport build.
    """
    checks = {
        "head": (gwf.oc.head_filerecord.array, gwf.output.head),
        "budget": (gwf.oc.budget_filerecord.array, gwf.output.budget),
    }
    for rtype, (filerecord, reader) in checks.items():
        if filerecord is None:
            raise FileNotFoundError(f"gwf OC has no {rtype} output configured; {hint}")
        fpath = ws / filerecord[0][0]
        if not fpath.is_file() or fpath.stat().st_size == 0:
            raise FileNotFoundError(
                f"gwf {rtype} output '{fpath}' is missing or empty; {hint}"
            )
        if not reader().get_times():
            raise ValueError(f"gwf {rtype} output '{fpath}' contains no times; {hint}")


# ---------------------------------------------------------------------------
# Notebook controls
# ---------------------------------------------------------------------------
class CheckboxRow(HBox):
    """Labeled row of check boxes whose value is the tuple of checked options."""

    value = traitlets.Tuple()

    def __init__(self, options, selected=(), description=""):
        self._options = tuple(options)
        self._boxes = []
        for option in self._options:
            box = Checkbox(
                value=option in selected,
                description=f"{option:g}" if isinstance(option, float) else str(option),
                indent=False,
                layout=Layout(width="auto"),
            )
            box.observe(self._sync, names="value")
            self._boxes.append(box)
        super().__init__([Label(description), *self._boxes])
        self._sync()

    def _sync(self, *_):
        checked = []
        for option, box in zip(self._options, self._boxes):
            if box.value:
                checked.append(option)
        self.value = tuple(checked)
