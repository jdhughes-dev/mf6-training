# MODFLOW 6 training notebooks

The hands-on core of the [MODFLOW 6 training](../../README.md): a collection of
Jupyter notebooks that each demonstrate one MODFLOW 6 capability, built and
post-processed with [FloPy](https://github.com/modflowpy/flopy). They are written
for students with limited-to-no Python or MODFLOW experience — every notebook
pairs plain-language markdown (what each step does, why it matters, and what to
look for in the results) with runnable code, and closes with a short recap.

Between them the notebooks cover building models from scratch with FloPy, driving
MODFLOW 6 live through its API, the advanced hydrologic packages (UZF, MAW, SFR,
LAK, MVR), adjoint-state sensitivity analysis, solute and heat transport,
variable-density flow, coastal boundaries, land subsidence, overland flow,
particle tracking, the XT3D flow formulation, unstructured-grid generation,
local grid refinement, and running models in parallel.

## How to use

1. **Set up the environment once.** Follow the [top-level README](../../README.md)
   to install [pixi](https://pixi.sh) and run `pixi install`; the first activation
   also installs MODFLOW 6 and the mp7 / Triangle / Gridgen executables the
   notebooks need.

2. **Launch JupyterLab** from the repository root and open any notebook:

   ```bash
   pixi run jupyter
   ```

3. **Run a notebook top to bottom.** Each one is self-contained: it builds its
   model, runs MODFLOW 6, and plots the results. Model input/output is written
   under `examples/notebooks/models/` (git-ignored), so nothing you run pollutes
   the repository.

4. **Units.** The synthetic-valley models are in meters and days, and the
   notebooks that use them show their results in meters. To see them in feet,
   set the environment variable `MF6_TRAINING_UNITS` to `feet` before starting
   JupyterLab (`MF6_TRAINING_UNITS=feet pixi run jupyter` on macOS or Linux,
   `$env:MF6_TRAINING_UNITS = "feet"` first in PowerShell), or uncomment the
   `[activation.env]` lines near the end of `pixi.toml`. The models themselves
   stay in meters; only the figures and printed results change.

5. **Where to start.** The `flopy-intro-*` notebooks are the guided introduction
   to building and post-processing a model with FloPy; after those, explore by
   topic using the tables below. The lettered notebooks are meant to be read in
   order — `flopy-intro-gwf-only-b` post-processes the model
   `flopy-intro-gwf-only-a` runs, `flopy-intro-gwt-b` adds transport to the flow
   model from `flopy-intro-gwt-a`, and the `mf6-api-*` (a → f) and `mf6-adv-*`
   notebooks build on a shared model. Each checks for and explains any
   prerequisites.

6. **Paired helper modules.** A few notebooks keep their bulkier setup in a
   same-named Python module (for example `mf6-gwt1d.ipynb` ↔ `mf6_gwt1d.py`,
   `mf6-gwe-stallman.ipynb` ↔ `mf6_gwe_stallman.py`). These are imported by the
   notebook, not run directly. The shared `mf6_notebook_helpers.py` and
   `mf6_mesh_helpers.py` provide utilities used across several notebooks.

7. **Smoke-test from the command line.** To confirm the fast notebooks still run
   end to end (this is what CI does), use the run script — with no arguments it
   runs a default subset, or pass specific paths:

   ```bash
   pixi run test-notebooks
   pixi run python scripts/run_notebooks.py examples/notebooks/mf6-gwt1d.ipynb
   ```

   A handful of notebooks are intentionally slow and are left out of the default
   set — for example `mf6-api-e-streamflow-augmentation`,
   `mf6-api-e-coastal-augmentation`, `mf6-api-f-nitrate-reduction`,
   `mf6-gwe-stallman`, `mf6-density-henry-hilleke`, the `mf6-adj-*` series, and
   `mf6-parallel` — but they still run. `mf6-coastal-ghb`, the two
   `mf6-coastal-density` notebooks, and `mf6-gwt-source-water` are left out for
   the same reason: each runs several simulations, taking 30 seconds to a few
   minutes. The `mf6-adv-*` notebooks take a few seconds each but build one
   model in turn, so they are run in order by hand. The two `flopy-intro-gwt`
   notebooks are out as well: they run the Voronoi-grid valley, which takes about
   a minute and a half the first time. `flopy-intro-gwt-a` skips that run when
   the output is already there, so it is quick to re-run but not from a clean
   checkout.

8. **Writing or editing a notebook.** [`STYLE.md`](STYLE.md) is the style guide
   for the markdown that accompanies the code: the voice, how much to explain,
   how to introduce a term, what a "What to look for" cell owes the reader, and
   the figure conventions.

> **Naming.** Notebooks are prefixed `mf6-` (or `flopy-` for the FloPy-basics
> introductions). A notebook's paired helper module shares its name with hyphens
> replaced by underscores (Python modules cannot contain hyphens).

## Student notebooks

For a longer, hands-on session, the notebooks can be handed out with the code
removed for students to write themselves:

```shell
pixi run student-notebooks
```

This writes a copy of every marked notebook to
[`../notebooks-students/`](../notebooks-students) with the prose,
the figures, and the scaffolding intact and the code the student is meant to
write replaced by a prompt and a `# your code here` placeholder, along with a
README saying the directory is generated. Pass notebook paths to convert only
some of them.

That directory sits beside this one rather than inside it so the relative paths
in the notebooks still resolve — several read `../data/...`, which would need a
different number of levels from a nested directory. Any paired helper module a
generated notebook imports is copied along with it, since the notebooks import
those by name from their own directory.

Which code is removed comes from markers in the notebook itself: a line

```python
# exercise: create the DIS package (3 layers, 21 rows, 20 columns)
```

marks the start of a solution, which runs to a `# end exercise` line or the end
of the cell. The marker line stays, so the text after the colon is the
instruction the student sees; the end marker is for cells where only part of the
code is the exercise and the rest — a fiddly legend, say — should be handed over
intact. Add markers to any notebook to make it available as a student notebook;
`flopy-intro-gwf-only-a` and `flopy-intro-gwf-only-b` are the worked examples of
the size and difficulty to aim for.

The generated directory is committed, so students can clone the repository and
start straight away without running anything. To keep it from drifting, a
pre-commit hook rebuilds it whenever a notebook changes; if that changes any
generated file the commit stops so you can stage the result. The same hook fails
on a marker that would leave a cell unparsable, which happens when the code after
an exercise sits inside a block the solution opened.

Rebuilding skips any student notebook with uncommitted changes, since that is
what a student part-way through one looks like, and says which it skipped. The
cost is that such a notebook stays stale until those changes are committed or
discarded; the benefit is that nobody's work is thrown away by someone else's
commit.

## The notebooks

### Getting started with FloPy

| Notebook | What it demonstrates |
|---|---|
| [`flopy-intro-gwf-only-a`](flopy-intro-gwf-only-a.ipynb) | Build a groundwater flow (GWF) model from scratch with FloPy — DIS, NPF, IC, RCH, WEL, RIV, OC — then write it and run MODFLOW 6. The guided starting point. |
| [`flopy-intro-gwf-only-b`](flopy-intro-gwf-only-b.ipynb) | Load the model `flopy-intro-gwf-only-a` ran, read its heads and cell-by-cell flows, and plot them in map view and cross section. |
| [`flopy-intro-gwt-a`](flopy-intro-gwt-a.ipynb) | Load, run, and inspect an existing GWF model of the synthetic valley on a Voronoi grid: view hydraulic conductivity, the water applied at the land surface (infiltration and evapotranspiration), and the simulated heads through time, and save what the transport model needs. A walk-through of how a MODFLOW 6 flow model is assembled. |
| [`flopy-intro-gwt-b`](flopy-intro-gwt-b.ipynb) | Add solute transport (GWT) on top of that flow model, coupled one-way through the Flow Model Interface (FMI), and plot concentrations through time. |

### Unstructured-grid generation

| Notebook | What it demonstrates |
|---|---|
| [`mf6-mesh-generation-rectilinear`](mf6-mesh-generation-rectilinear.ipynb) | Build structured (DIS) grids over a watershed: constant spacing, variable spacing that refines toward the river, and a local grid refinement (LGR) grid with a nested child. |
| [`mf6-mesh-generation-gridgen`](mf6-mesh-generation-gridgen.ipynb) | Build a quadtree unstructured (DISV) grid with the Gridgen program, refining cells near the river and the area of interest. |
| [`mf6-mesh-generation-triangle-voronoi`](mf6-mesh-generation-triangle-voronoi.ipynb) | Build triangular and Voronoi unstructured (DISV) grids over the same watershed with the Triangle program. |
| [`mf6-mesh-generation-mgu-structured`](mf6-mesh-generation-mgu-structured.ipynb) | Build a regular and a graded structured (DIS) grid of the synthetic valley with modflow-grid-utils, with pass-through cells where the clay is missing, and get the cellids of the lake, wells, and stream for the LAK, MAW, and RIV packages. |
| [`mf6-mesh-generation-mgu-triangle`](mf6-mesh-generation-mgu-triangle.ipynb) | Build a triangular (DISV) grid of the synthetic valley with modflow-grid-utils, refined around the features and improved, with the ghost nodes of the GNC package, and get the cellids of its LAK, MAW, and RIV packages. |
| [`mf6-mesh-generation-mgu-voronoi`](mf6-mesh-generation-mgu-voronoi.ipynb) | Build a Voronoi (DISV) grid of the synthetic valley with modflow-grid-utils, refined around the features and smoothed with Lloyd's method, with the lake shore on the cell faces, and get the cellids of its LAK, MAW, and RIV packages. |
| [`mf6-mesh-generation-mgu-layered-voronoi`](mf6-mesh-generation-mgu-layered-voronoi.ipynb) | Stack a fine Voronoi grid for the upper aquifer over a coarse one for the lower aquifer (DISU) with modflow-grid-utils, joined by vertical ghost nodes, and get the cellids of its LAK, MAW, and RIV packages. |

### Controlling MODFLOW 6 with the API

Driving a running model through [modflowapi](https://github.com/MODFLOW-USGS/modflowapi) and the `libmf6` shared library.

| Notebook | What it demonstrates |
|---|---|
| [`mf6-api-a-basic`](mf6-api-a-basic.ipynb) | Basic API use: step a model through time with `update()` and read its state, introducing the API lifecycle and callback mechanism. |
| [`mf6-api-b-convergence`](mf6-api-b-convergence.ipynb) | Monitor solver convergence live by driving a manual solver loop through the API. |
| [`mf6-api-c-recharge-callback`](mf6-api-c-recharge-callback.ipynb) | Change a model input (recharge) while the simulation is running, using a modflowapi callback. |
| [`mf6-api-d-reverse-drain`](mf6-api-d-reverse-drain.ipynb) | Add a head-dependent boundary (a reverse drain) directly through the API package. |
| [`mf6-api-e-streamflow-augmentation`](mf6-api-e-streamflow-augmentation.ipynb) | Augment streamflow with a prediction well whose pumping rate is recomputed each outer iteration from the simulated SFR flow. |
| [`mf6-api-e-coastal-augmentation`](mf6-api-e-coastal-augmentation.ipynb) | Run the same operating rule on the coastal valley, with the sea as a GHB at the equivalent freshwater head: the well draws most of its water from the sea, so the stream keeps 55 percent of the water pumped instead of about 6 percent. |
| [`mf6-api-f-nitrate-reduction`](mf6-api-f-nitrate-reduction.ipynb) | Couple three transport models through a first-order sequential reaction chain via API callbacks. |

### Advanced hydrologic packages

Each notebook swaps one boundary condition of a shared, calibrated model for an advanced package.

| Notebook | What it demonstrates |
|---|---|
| [`mf6-adv-uzf`](mf6-adv-uzf.ipynb) | Unsaturated Zone Flow (UZF): route infiltration through an unsaturated column before it reaches the water table. |
| [`mf6-adv-maw`](mf6-adv-maw.ipynb) | Multi-Aquifer Well (MAW): represent a single well screened across several layers and compute its exchange with each. |
| [`mf6-adv-lak`](mf6-adv-lak.ipynb) | Lake (LAK): simulate the lake level, how far the lake spreads, and its exchange with the groundwater system. |
| [`mf6-adv-sfr`](mf6-adv-sfr.ipynb) | Streamflow Routing (SFR): route flow between connected stream reaches that exchange water with the aquifer. |
| [`mf6-adv-mvr`](mf6-adv-mvr.ipynb) | Water Mover (MVR): send runoff and the water of the seepage drains to the lake (LAK) or the stream (SFR) the land surface drains to. |
| [`mf6-adv-processing`](mf6-adv-processing.ipynb) | Run the assembled advanced model and evaluate it — head residuals against the truth, pumping-induced drawdown, streamflow capture, and the lake level. |

### Adjoint sensitivity analysis

Adjoint-state sensitivity analysis with [mf6adj](https://github.com/INTERA-Inc/mf6adj): one backward
solve per performance measure returns the sensitivity of that measure to every parameter in every cell.

| Notebook | What it demonstrates |
|---|---|
| [`mf6-adj-capture`](mf6-adj-capture.ipynb) | Streamflow and lake capture: define a performance measure on the SFR and LAK exchange, read the capture fraction from the sensitivity to a well rate, map where hydraulic conductivity controls capture, and check the result with a two-run difference. |
| [`mf6-adj-coastal-capture`](mf6-adj-coastal-capture.ipynb) | Split one well's capture three ways on the coastal valley, with the sea represented as a GHB at the equivalent freshwater head: one measure per outlet, the divide where the sea overtakes the stream, and the flow a foot of sea-level rise adds. |
| [`mf6-adj-theis`](mf6-adj-theis.ipynb) | Verify the method: on an idealised confined aquifer that meets the Theis assumptions, compare the drawdown at several observation wells from two MODFLOW 6 runs, from superposed adjoint sensitivities, and from the Theis equation. |
| [`mf6-adj-drawdown3d`](mf6-adj-drawdown3d.ipynb) | Take the same superposition to a water-table aquifer over a confined one, pumped by a well in each: rebuild the drawdown in both layers, price any pumping rates from drop-down multipliers without rerunning the model, and see why the reconstruction is no longer exact once a water table is involved. |

### Land subsidence

| Notebook | What it demonstrates |
|---|---|
| [`mf6-csub`](mf6-csub.ipynb) | Skeletal Storage, Compaction, and Subsidence (CSUB): pumping-induced land subsidence in a layered aquifer system (adapted from `ex-gwf-csub-p04`), run with **no-delay** vs **delay** interbeds and compared by their maximum subsidence at the end of the simulation. |

### Overland flow

The overland-flow (OLF) model is a distinct MODFLOW 6 model type — a sibling of GWF, GWT, GWE, and PRT — that routes water over the land surface.

| Notebook | What it demonstrates |
|---|---|
| [`mf6-olf`](mf6-olf.ipynb) | Overland flow with the OLF model and its Diffusive Wave (DFW) package on a 2-D grid (adapted from the `test_olf_dis` example): steady sheet flow across a plane and around an inactive block, run for several Manning's `n` values to show that discharge scales as 1/`n` while the fixed-boundary stage does not. Plotting is in the paired `mf6_olf.py`. |

### Transport and variable-density flow

| Notebook | What it demonstrates |
|---|---|
| [`mf6-gwt1d`](mf6-gwt1d.ipynb) | One-dimensional solute transport (GWT) in a steady flow field; compare advection schemes, cell size, and time step against an analytical solution to study numerical dispersion, with the exercises driven by notebook controls. |
| [`mf6-gwt-plume`](mf6-gwt-plume.ipynb) | Two-dimensional solute transport on a Voronoi (DISV) grid: a contaminant plume spreading from a point source on a freshwater island, with transport run from saved flow output through the Flow Model Interface (FMI). |
| [`mf6-gwt-source-water`](mf6-gwt-source-water.ipynb) | Source-water identification: label the lake, the recharge, and the water already in the aquifer one at a time, and read the fraction of each well's water that came from each, checking that the fractions add to 1. |
| [`mf6-density-bubble`](mf6-density-bubble.ipynb) | Variable-density flow (BUY): a dense saltwater bubble sinking through fresh water, coupling GWF and GWT. |
| [`mf6-density-henry-hilleke`](mf6-density-henry-hilleke.ipynb) | Coupled variable-density flow with heat (GWF + GWT + GWE + PRT): a Henry-type saltwater intrusion in which temperature also affects fluid density. |

### Coastal boundaries

| Notebook | What it demonstrates |
|---|---|
| [`mf6-coastal-ghb`](mf6-coastal-ghb.ipynb) | Put the sea along the southern edge of the synthetic valley with a general-head boundary (GHB) at sea level, and measure how much of the river's and the stream's discharge the coast takes. The starting point for a variable-density valley. |
| [`mf6-coastal-density`](mf6-coastal-density.ipynb) | Couple flow and transport on the coastal valley and let the Buoyancy (BUY) package make sea water heavier than fresh water: the saltwater wedge, the circulation cell it drives, and what changes when buoyancy is switched off. |
| [`mf6-coastal-density-advanced`](mf6-coastal-density-advanced.ipynb) | The same saltwater intrusion on the advanced valley (SFR, LAK, UZF, MAW, MVR), including how SSM handles the advanced packages and why the mover needs an MVT package. |

### Heat transport

| Notebook | What it demonstrates |
|---|---|
| [`mf6-gwe-stallman`](mf6-gwe-stallman.ipynb) | Groundwater energy transport (GWE): 1-D transient heat conduction and advection under a sinusoidal surface temperature (the Stallman problem), compared to the analytical solution. |

### Particle tracking (PRT)

| Notebook | What it demonstrates |
|---|---|
| [`mf6-prt-backward`](mf6-prt-backward.ipynb) | Backward particle tracking to delineate a well's capture zone, cross-checked against MODPATH 7. |
| [`mf6-prt-voronoi`](mf6-prt-voronoi.ipynb) | Particle tracking on a Voronoi (DISV) grid with an XT3D flow field and a coupled GWE model. |
| [`mf6-prt-watertable`](mf6-prt-watertable.ipynb) | Particle tracking through a water table that wets and dries, contrasting the standard and Newton flow formulations. |

### XT3D flow formulation

| Notebook | What it demonstrates |
|---|---|
| [`mf6-xt3d-unstructured`](mf6-xt3d-unstructured.ipynb) | The XT3D formulation for more accurate flows on an unstructured (DISV) grid with a quadtree-refined interior. |
| [`mf6-xt3d-whirls`](mf6-xt3d-whirls.ipynb) | Fully 3D anisotropy with XT3D, producing spiral "groundwater whirls" visualized with particle tracking. |

### Grid refinement, model splitting, and parallel runs

| Notebook | What it demonstrates |
|---|---|
| [`mf6-lgr-flopy`](mf6-lgr-flopy.ipynb) | Local grid refinement (LGR): couple a coarse parent and a nested finer child GWF model through a GWF-GWF exchange, built with FloPy's `Lgr` utility. |
| [`mf6-model-splitting-with-flopy`](mf6-model-splitting-with-flopy.ipynb) | Split a single model into submodels with FloPy's `Mf6Splitter` (manual and load-balanced partitions) for parallel or serial runs, then reassemble the results. |
| [`mf6-parallel`](mf6-parallel.ipynb) | Build and run a model in parallel across multiple processes (MPI), then reassemble and interpret the combined solution. |
