import math
import os
import time

import pythoncom
import win32com.client

from tools import hfss_sim
from tools.antenna_calcs import (
    patch_dimensions,
    patch_layout,
    monopole_layout,
    dipole_layout,
)


# --------------------------------------------------------------------------
# port definitions
#
# Each antenna generator creates a "PortSheet" rectangle that spans the gap
# between the ground plane and the driven conductor. The lumped port is
# placed on that sheet; the integration line is derived from the real sheet
# geometry because HFSS rejects a port whose line misses the sheet.
# --------------------------------------------------------------------------

PATCH_PORT = {"sheet": "PortSheet", "impedance": 50}

MONOPOLE_PORT = {"sheet": "PortSheet", "impedance": 50}

DIPOLE_PORT = {"sheet": "PortSheet", "impedance": 50}

YAGI_PORT = {"sheet": "PortSheet", "impedance": 50}


def _names(design, module_name, getter, *args):
    """Read back names from an HFSS module (empty list when unavailable).

    ``getter`` is the module method name, e.g. ``"GetExcitations"`` or
    ``"GetSetups"``.  ``args`` are extra arguments for sweep listings
    (``GetSweeps`` needs the setup name).
    """

    try:
        module = design.GetModule(module_name)
        return [str(item) for item in (getattr(module, getter)(*args) or [])]
    except Exception:      # noqa: BLE001 - treat as "nothing exists yet"
        return []


def _run_simulation(
    design,
    project,
    port,
    frequency_ghz,
    results_dir,
    project_path=None,
    port_count=1,
    solve=True,
    span_ghz=0.5,
    sweep_count=101,
    setup_name="Setup1",
    sweep_name="Sweep1",
):
    """Excite, set up, solve and extract results for a generated antenna."""

    summary = {
        "setup": None,
        "sweep": None,
        "solved": False,
        "results_dir": results_dir,
    }

    # The builders (e.g. the Yagi prototype) now create the port, setup
    # and sweep themselves so the project can be solved by hand from the
    # UI.  Re-running /hfss/simulate must then REUSE what is already
    # there instead of failing on duplicate names.
    existing_excitations = _names(design, "BoundarySetup", "GetExcitations")

    # HFSS reports excitations as "LumpedPort1:1", so match by prefix.
    if any(name.startswith("LumpedPort1") for name in existing_excitations):
        summary["port"] = {"name": "LumpedPort1", "reused": True}
    else:
        port_info = hfss_sim.assign_lumped_port(
            design, name="LumpedPort1", **port
        )
        summary["port"] = port_info

    existing_setups = _names(design, "AnalysisSetup", "GetSetups")

    if setup_name in existing_setups:
        summary["setup"] = setup_name
        summary["setup_reused"] = True
    else:
        setup = hfss_sim.create_driven_setup(
            design, setup_name, frequency_ghz=frequency_ghz
        )
        summary["setup"] = setup["setup"]

    window = hfss_sim.default_sweep(frequency_ghz, span_ghz, sweep_count)

    existing_sweeps = _names(design, "AnalysisSetup", "GetSweeps", setup_name)

    if sweep_name in existing_sweeps:
        summary["sweep"] = sweep_name
        summary["sweep_reused"] = True
    else:
        sweep = hfss_sim.create_frequency_sweep(
            design,
            setup_name,
            sweep_name,
            start_ghz=window["start_ghz"],
            stop_ghz=window["stop_ghz"],
            count=window["count"],
        )
        summary["sweep"] = sweep["sweep"]

    if project_path:
        try:
            os.makedirs(os.path.dirname(project_path), exist_ok=True)
            project.SaveAs(project_path, True)
            summary["project_path"] = project_path
        except Exception as exc:      # noqa: BLE001 - saving must not abort
            summary["project_save_error"] = str(exc)

    if not solve:
        return summary

    hfss_sim.solve_setup(design, setup_name)
    summary["solved"] = True

    solution = f"{setup_name} : {sweep_name}"

    data = hfss_sim.extract_s_parameters(
        design, solution, results_dir, port_count=port_count
    )
    summary["s_parameters"] = data
    summary["summary"] = hfss_sim.summarise_s_parameters(
        data, frequency_hz=frequency_ghz * 1e9
    )
    summary["resonance_hz"] = hfss_sim.resonant_frequency(data, "S11")

    try:
        summary["antenna_parameters"] = hfss_sim.extract_antenna_parameters(
            design, setup_name
        )
    except Exception as exc:      # noqa: BLE001 - antenna params are optional
        summary["antenna_parameters"] = {"error": str(exc)}

    return summary


def create_project():

    pythoncom.CoInitialize()

    try:

        app = win32com.client.Dispatch(
            "Ansoft.ElectronicsDesktop"
        )

        desktop = app.GetAppDesktop()

        project = desktop.NewProject()

        project.InsertDesign(
            "HFSS",
            "PatchAntenna",
            "DrivenModal",
            ""
        )

        return {
            "status": "HFSS project created"
        }

    finally:
        pythoncom.CoUninitialize()


def create_bsfa_band_stop_filter(frequency_ghz=5.72):
    '''Build the BSFA band-stop filter (RF choke) from the saved design.

    Reference design is 5.72 GHz; all dimensions scale with wavelength so the
    filter can be built at any frequency. Geometry follows bsfa1_rebuild.py.
    '''

    pythoncom.CoInitialize()

    try:
        app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
        desktop = app.GetAppDesktop()

        project = desktop.NewProject()
        project.InsertDesign("HFSS", "BSFAntenna", "DrivenModal", "")
        design = project.SetActiveDesign("BSFAntenna")
        editor = design.SetActiveEditor("3D Modeler")

        # Reference frequency and scale factor (wavelength scaling).
        f0 = 5.72
        scale = f0 / frequency_ghz

        h = 1.6 * scale
        W = 3.0 * scale
        Ls = 6.0 * scale
        d = 7.19 * scale
        Wst = 1.0 * scale
        xc = 24.0 * scale

        def mm(v):
            return f"{v}mm"

        # ------------------------------------------------------------- substrate
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", mm(-13 * scale),
                "YPosition:=", mm(-13.5 * scale),
                "ZPosition:=", "0mm",
                "XSize:=", mm(48 * scale),
                "YSize:=", mm(27 * scale),
                "ZSize:=", mm(h),
            ],
            ["NAME:Attributes", "Name:=", "Substrate"],
        )

        # ---------------------------------------------------------------- ground
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", mm(1.5 * scale),
                "YStart:=", mm(-13.5 * scale),
                "ZStart:=", "0mm",
                "Width:=", mm(33.5 * scale),
                "Height:=", mm(27 * scale),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Ground"],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", "0mm",
                "YStart:=", mm(-W / 2),
                "ZStart:=", "0mm",
                "Width:=", mm(4 * scale),
                "Height:=", mm(W),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Notch"],
        )
        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Ground",
                "Tool Parts:=", "Notch",
            ],
            ["NAME:SubtractParameters", "KeepOriginals:=", False],
        )

        # -------------------------------- top metal: feed + disc + stubs
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", "0mm",
                "YStart:=", mm(-W / 2),
                "ZStart:=", mm(h),
                "Width:=", mm(35 * scale),
                "Height:=", mm(W),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Feed"],
        )

        editor.CreateCircle(
            [
                "NAME:CircleParameters",
                "XCenter:=", mm(-12 * scale),
                "YCenter:=", "0mm",
                "ZCenter:=", mm(h),
                "Radius:=", mm(13 * scale),
                "WhichAxis:=", "Z",
                "NumSegments:=", "0",
            ],
            ["NAME:Attributes", "Name:=", "Patch"],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", mm(-13 * scale),
                "YStart:=", mm(13.5 * scale),
                "ZStart:=", mm(h),
                "Width:=", mm(-13 * scale),
                "Height:=", mm(-27.5 * scale),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Clip"],
        )
        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Patch",
                "Tool Parts:=", "Clip",
            ],
            ["NAME:SubtractParameters", "KeepOriginals:=", False],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", mm(xc - d / 2 - Wst / 2),
                "YStart:=", mm(W / 2),
                "ZStart:=", mm(h),
                "Width:=", mm(Wst),
                "Height:=", mm(Ls),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Stub1"],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", mm(xc + d / 2 - Wst / 2),
                "YStart:=", mm(-W / 2 - Ls),
                "ZStart:=", mm(h),
                "Width:=", mm(Wst),
                "Height:=", mm(Ls),
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Stub2"],
        )

        editor.Unite(
            [
                "NAME:Selections",
                "Selections:=", "Feed,Patch,Stub1,Stub2",
            ],
            ["NAME:UniteParameters", "KeepOriginals:=", False],
        )

        # ------------------------------------------------- wave port sheet + PEC cap
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", mm(35 * scale),
                "YStart:=", mm(-6 * scale),
                "ZStart:=", mm(-2 * scale),
                "Width:=", mm(12 * scale),
                "Height:=", mm(10 * scale),
                "WhichAxis:=", "X",
            ],
            ["NAME:Attributes", "Name:=", "Rectangle1"],
        )

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", mm(35 * scale),
                "YPosition:=", mm(-6 * scale),
                "ZPosition:=", mm(-2 * scale),
                "XSize:=", mm(1.56 * scale),
                "YSize:=", mm(12 * scale),
                "ZSize:=", mm(10 * scale),
            ],
            ["NAME:Attributes", "Name:=", "pecCap1"],
        )

        # ----------------------------------------------------- air region
        air_x0 = -30.4825174825175 * scale
        air_x1 = 54.0425174825175 * scale
        air_y0 = -30.9825174825175 * scale
        air_y1 = 30.9825174825175 * scale
        air_z0 = -19.4825174825175 * scale
        air_z1 = 25.4825174825175 * scale
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", mm(air_x0),
                "YPosition:=", mm(air_y0),
                "ZPosition:=", mm(air_z0),
                "XSize:=", mm(air_x1 - air_x0),
                "YSize:=", mm(air_y1 - air_y0),
                "ZSize:=", mm(air_z1 - air_z0),
            ],
            ["NAME:Attributes", "Name:=", "RadiatingSurface"],
        )

        # ------------------------------------------------------------- materials
        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "Substrate",
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", '"FR4_epoxy"',
                "SolveInside:=", True,
            ],
        )
        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "pecCap1",
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", '"pec"',
                "SolveInside:=", False,
            ],
        )

        # ------------------------------------------------------------- boundaries
        boundary_module = design.GetModule("BoundarySetup")
        boundary_module.AssignPerfectE(
            [
                "NAME:PerfE1",
                "Objects:=", ["Ground", "Feed"],
                "InfGroundPlane:=", False,
            ]
        )
        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=", ["RadiatingSurface"],
            ]
        )

        # Wave port on Rectangle1.
        face, positions = hfss_sim.sheet_geometry(editor, "Rectangle1")
        start = [35 * scale, 0, -2 * scale]
        end = [35 * scale, 0, 8 * scale]
        boundary_module.AssignWavePort(
            [
                "NAME:1",
                "Faces:=", [int(face)],
                "NumModes:=", 1,
                "RenormalizeAllTerminals:=", True,
                "DoDeembed:=", False,
                [
                    "NAME:Modes",
                    [
                        "NAME:Mode1",
                        "ModeNum:=", 1,
                        "UseIntLine:=", True,
                        [
                            "NAME:IntLine",
                            "Start:=", [mm(start[0]), mm(start[1]), mm(start[2])],
                            "End:=", [mm(end[0]), mm(end[1]), mm(end[2])],
                        ],
                        "AlignmentGroup:=", 0,
                    ],
                ],
                "ShowReporterFilter:=", False,
                "ReporterFilter:=", [True],
            ]
        )

        # ------------------------------------------------------------------ setup
        setup = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=frequency_ghz,
            max_delta_s=0.02, max_passes=10,
        )

        # Override setup frequency property to the design frequency (create_driven_setup
        # already uses frequency_ghz as the solution frequency). Set max delta etc. via
        # the created setup is already done.

        sweep_start = 3.0 * (frequency_ghz / f0)
        sweep_stop = 15.0 * (frequency_ghz / f0)
        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep1",
            start_ghz=sweep_start,
            stop_ghz=sweep_stop,
            count=101,
        )

        return {
            "status": "BSFA band-stop filter geometry created",
            "frequency_ghz": frequency_ghz,
            "note": "Band-stop filter for RF chokes (disc monopole on FR4 with notch stubs).",
            "port": {"name": "1", "type": "wave"},
            "setup": "Setup1",
            "sweep": "Sweep1",
            "objects": [
                "Substrate", "Ground", "Notch", "Feed", "Patch", "Clip",
                "Stub1", "Stub2", "Rectangle1", "pecCap1", "RadiatingSurface",
            ],
        }

    finally:
        pythoncom.CoUninitialize()


# --------------------------------------------------------------------------
# build + simulate
# --------------------------------------------------------------------------

DESIGN_NAMES = {
    "patch": "PatchAntenna",
    "monopole": "MonopoleAntenna",
    "dipole": "DipoleAntenna",
    "yagi": "YagiUdaPrototype",
    "bsfa": "BSFAntenna",
    "slot": "SlotAntenna",
    "loop": "LoopAntenna",
    "horn": "HornAntenna",
    "lpda": "LPDAAntenna",
    "helix": "Helix",
    "vivaldi": "Vivaldi",
    "patch_array": "PatchArray",
    "lowpass": "Lowpass",
    "highpass": "Highpass",
}

PORT_DEFINITIONS = {
    "patch": PATCH_PORT,
    "monopole": MONOPOLE_PORT,
    "dipole": DIPOLE_PORT,
    "yagi": YAGI_PORT,
    "bsfa": {},
    "slot": {"sheet": "PortSheet", "impedance": 50},
    "loop": {"sheet": "PortSheet", "impedance": 50},
    "horn": {},
    "lpda": {},
    "helix": {},
    "vivaldi": {},
    "patch_array": {},
    "lowpass": {},
    "highpass": {},
}

DEFAULT_RESULTS_ROOT = r"C:\CircuitGen\results"

# Keep PyAEDT desktop instances alive so HFSS stays open for the user.
_PYAEDT_KEEPALIVE = []


def _patch_pyaedt_error_reporting():
    """Stop PyAEDT's error reporter from hiding the real failure.

    PyAEDT's ``_exception`` helper reads the last AEDT message and slices it
    at ``"[error]"`` with ``str.index``. When the last message merely contains
    the word "error" (a warning, say) but not that exact tag, the reporter
    itself raises ``ValueError: substring not found`` and that secondary
    failure replaces the original error the caller sees.

    The reporter is logging only, so wrap it and ignore its own failures.
    """

    try:
        from ansys.aedt.core.generic import general_methods as _gm
    except Exception:      # noqa: BLE001 - PyAEDT not importable yet
        return

    if getattr(_gm, "_circuitgen_patched", False):
        return

    _original = _gm._exception

    def _safe_exception(ex_info, func, args, kwargs, message="Type Error"):
        try:
            return _original(ex_info, func, args, kwargs, message)
        except Exception:  # noqa: BLE001 - never mask the original error
            return None

    _gm._exception = _safe_exception
    _gm._circuitgen_patched = True


def _reset_pyaedt_design(hfss):
    """Clear a reused HFSS design so a rebuild starts from scratch.

    PyAEDT reuses an already-running desktop, so a second build would
    otherwise collide with whatever the previous one left behind
    (``Region object already exists``, ``duplicate boundary name: 'Rad1'``).
    """

    try:
        hfss.modeler.delete()
    except Exception:      # noqa: BLE001 - design already empty
        pass

    try:
        setup_names = list(hfss.setup_names)
    except Exception:          # noqa: BLE001 - no setups yet
        setup_names = []

    for setup_name in setup_names:
        try:
            hfss.delete_setup(setup_name)
        except Exception:      # noqa: BLE001 - never block the rebuild
            pass

    # PyAEDT reads ``setup.sweeps`` from the parsed .aedt file on disk, not
    # from the live design. Until the project is re-saved, that file still
    # lists the deleted setup and its sweep, so the next
    # ``create_frequency_sweep(name="Sweep")`` sees a phantom "Sweep", warns
    # and renames the real one (``Sweep_9E1UB4``). Save and drop the cached
    # parse so the rebuild starts from a clean file.
    try:
        hfss.save_project()
    except Exception as exc:       # noqa: BLE001 - never block the rebuild
        print(f"[reset] save_project raised {type(exc).__name__}: {exc}")

    try:
        from ansys.aedt.core.generic.settings import inner_project_settings
        inner_project_settings.properties.pop(
            os.path.normpath(hfss.project_file), None
        )
    except Exception as exc:       # noqa: BLE001 - cache is an optimization
        print(f"[reset] cache clear raised {type(exc).__name__}: {exc}")


# Only this many solved PyAEDT desktops stay open (newest first); older
# ones are closed so repeated builds/optimizations do not accumulate
# multi-GB AEDT processes for the lifetime of the server.
_PYAEDT_KEEPALIVE_MAX = 2


def _keep_pyaedt(hfss):
    """Track a live PyAEDT session, releasing the oldest ones past the cap."""

    _PYAEDT_KEEPALIVE.append(hfss)
    while len(_PYAEDT_KEEPALIVE) > _PYAEDT_KEEPALIVE_MAX:
        old = _PYAEDT_KEEPALIVE.pop(0)
        try:
            old.release_desktop(close_projects=True, close_desktop=True)
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass


def _pyaedt_extract_s11(hfss, setup_name="Setup1", sweep_name="Sweep", ports=1):
    """Read the S-parameter sweep of a PyAEDT session in the standard shape.

    ``get_touchstone_data`` builds ``TouchstoneData`` objects that require
    scikit-rf (not installed), so the report data is pulled directly through
    ``post.get_solution_data`` instead and shaped like COM ``extract_s_parameters``
    output: ``{"S11": {"frequencies_hz", "traces"}, ...}``.
    """

    solution = f"{setup_name} : {sweep_name}"
    expressions = [f"S({i},{j})" for i in range(1, ports + 1)
                   for j in range(1, ports + 1)]
    sol = hfss.post.get_solution_data(
        expressions=expressions, setup_sweep_name=solution
    )
    freqs = [float(f) for f in sol.primary_sweep_values]
    # Frequencies are expected in Hz; tolerate GHz coming back instead.
    if freqs and max(freqs) < 1e6:
        freqs = [f * 1e9 for f in freqs]

    results = {}
    for i in range(1, ports + 1):
        for j in range(1, ports + 1):
            label = f"S{i}{j}"
            mag_expr = f"S({i},{j})"
            db_expr = f"dB(S({i},{j}))"
            # data_db20 computes 20*log10(magnitude) itself: pass it the raw
            # S expression. Passing the dB form would log the dB value again
            # (e.g. -8 dB would come back as +18 dB).
            results[label] = {
                "expression": mag_expr,
                "frequencies_hz": freqs,
                "traces": {
                    mag_expr: [float(v) for v in sol.data_magnitude(mag_expr)],
                    db_expr: [float(v) for v in sol.data_db20(mag_expr)],
                },
                "errors": {},
            }
    return results


OPTIMIZE_STRATEGIES = (
    "lpda", "yagi", "patch", "monopole", "dipole", "loop",
    "slot", "horn", "helix", "vivaldi", "patch_array",
)


def _patch_inset_mm(length_mm, s11_db, current_inset_mm=0.0):
    """Inset-feed depth (mm) that matches a measured patch dip to 50 ohm.

    At resonance the patch input resistance falls from the radiating edge
    inward as R_in(d) = R_edge * cos^2(pi*d/L), and |S11| is invariant along
    the 50 ohm feed line, so the measured dip gives the resistance currently
    seen at the port. With no inset yet that is R_edge itself; with an inset
    already applied it is R_in(d), which is divided back out by the same
    cos^2 law before solving R_in(d_new) = 50 for the next depth. Returns
    ``None`` when the dip is too shallow to trust or the edge resistance is
    already near 50 ohm (an inset only lowers R further).
    """

    if s11_db is None or s11_db > -3.0:
        return None
    gamma = 10.0 ** (float(s11_db) / 20.0)
    if gamma <= 0.0 or gamma >= 0.98:
        return None
    r_meas = 50.0 * (1.0 + gamma) / (1.0 - gamma)
    r_edge = r_meas
    if current_inset_mm > 0 and length_mm > 0:
        cosine = math.cos(math.pi * min(float(current_inset_mm), 0.95 * length_mm) / length_mm)
        if cosine < 0.2:
            return None
        r_edge = r_meas / (cosine * cosine)
    if r_edge <= 52.0:
        return None
    depth = length_mm * math.acos(math.sqrt(50.0 / r_edge)) / math.pi
    depth = min(max(depth, 0.2), 0.45 * length_mm)
    return round(depth, 4)


def optimize_antenna(
    antenna_type: str,
    frequency_ghz: float,
    results_dir: str = None,
    target_s11_db: float = -18.0,
    max_iterations: int = 3,
    **build_kwargs,
) -> dict:
    """Iteratively tune a modelled antenna and return the best S11 result.

    Supported auto-tune strategies:

    * ``lpda`` - scale-invariant geometry, tune ``element_scale`` so the
      resonance lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``yagi`` - tune the driven element length (``driven_length_mm``) so the
      resonance lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``patch`` - tune the patch length (``length_mm``) so the resonance lands
      on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``monopole`` - tune the monopole radiator length (``length_mm``) so the
      resonance lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``dipole`` - tune the dipole length (``length_mm``) so the resonance
      lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``loop`` - tune the loop major radius (``radius_mm``) so the resonance
      lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``slot`` - tune the slot length (``slot_length_mm``) so the resonance
      lands on ``frequency_ghz`` with S11 <= ``target_s11_db``.
    * ``horn`` / ``helix`` / ``vivaldi`` / ``patch_array`` - tune the
      wavelength-scaled geometry via ``geom_scale`` so the resonance lands
      on ``frequency_ghz`` with S11 <= ``target_s11_db``.

    Each iteration rebuilds the design, solves the sweep and reads S11 back,
    then proposes the next geometry scale from the measured resonance.
    """

    key = str(antenna_type).lower()
    f_target_hz = float(frequency_ghz) * 1e9

    strategy = {
        "lpda": "element_scale",
        "yagi": "driven_length",
        "patch": "patch_length",
        "monopole": "monopole_length",
        "dipole": "dipole_length",
        "loop": "loop_radius",
        "slot": "slot_length",
        "horn": "geom_scale",
        "helix": "geom_scale",
        "vivaldi": "geom_scale",
        "patch_array": "geom_scale",
    }.get(key)

    if key not in OPTIMIZE_STRATEGIES or strategy is None:
        return {
            "antenna_type": key,
            "frequency_ghz": frequency_ghz,
            "build": None,
            "simulation": {"solved": False, "status": "optimization skipped"},
            "optimization": {
                "status": "skipped",
                "strategy": None,
                "reason": f"no auto-tune strategy for antenna type '{key}'",
            },
        }

    overrides = dict(build_kwargs)
    best_overrides = dict(build_kwargs)
    iterations = []
    converged = False
    best = None

    for i in range(max(1, int(max_iterations))):
        # HFSS COM calls can transiently fail right after a solve inside the
        # same desktop session; retry the rebuild once before giving up.
        attempt = 0
        while True:
            try:
                result = simulate_antenna(
                    antenna_type=key,
                    frequency_ghz=frequency_ghz,
                    results_dir=results_dir,
                    solve=True,
                    optimize=False,
                    target_s11_db=target_s11_db,
                    **overrides,
                )
                break
            except Exception:  # noqa: BLE001 - bounded retry, then surface
                attempt += 1
                if attempt >= 2:
                    raise
                time.sleep(10.0)
        sim = result.get("simulation") or {}
        s_data = sim.get("s_parameters") or {}
        s11 = (sim.get("summary") or {}).get("S11") or {}
        s11_db = s11.get("value_db")
        resonance_hz = sim.get("resonance_hz")
        dip_hz = hfss_sim.resonant_frequency(s_data, "S11") if s_data else None

        entry = {
            "iteration": i,
            "s11_db": s11_db,
            "resonance_hz": resonance_hz,
            "dip_hz": dip_hz,
        }

        # Deepest dip of the whole sweep: broadband designs (horn) can have
        # their global minimum wander between modes, so the depth of the best
        # dip relative to the target value tells us whether the target is
        # matched even when the reported resonance is elsewhere.
        dip_db = None
        if s_data:
            try:
                trace_db, _ = hfss_sim._trace_values(
                    s_data.get("S11") or {}, prefer_db=True
                )
                vals = [v for v in trace_db if isinstance(v, (int, float))]
                if vals:
                    dip_db = min(vals)
                entry["dip_db"] = dip_db
            except Exception:  # noqa: BLE001 - dip depth is advisory only
                pass
        iterations.append(entry)

        if best is None or (s11_db is not None and (best.get("s11_db") is None or s11_db < best["s11_db"])):
            best = dict(entry)
            best["build"] = result.get("build")
            best["simulation"] = sim
            best_overrides = dict(overrides)

        on_target_resonance = (
            resonance_hz is not None
            and abs(resonance_hz - f_target_hz) <= max(0.02 * f_target_hz, 1e6)
        )
        near_best_dip = (
            dip_db is not None
            and s11_db is not None
            and s11_db <= dip_db + 3.0
        )
        converged = bool(
            s11_db is not None
            and s11_db <= target_s11_db
            and (on_target_resonance or near_best_dip)
        )

        if converged or i == max(1, int(max_iterations)) - 1:
            break

        # Propose the next geometry scale from the best configuration seen
        # so far: the tuned designs are wavelength-scaled, so the resonance
        # tracks inversely with the knob.
        if strategy == "element_scale":
            scale = float(best_overrides.get("element_scale") or 1.43)
            if dip_hz and dip_hz > 0:
                proposed = scale * dip_hz / f_target_hz
                if proposed == scale:
                    break
                best_overrides["element_scale"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "driven_length":
            driven = float(best_overrides.get("driven_length_mm") or 56.0)
            if resonance_hz and resonance_hz > 0:
                proposed = round(driven * resonance_hz / f_target_hz, 4)
                if proposed == driven:
                    break
                best_overrides["driven_length_mm"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "patch_length":
            length_mm = float(
                best_overrides.get("length_mm")
                or ((best or {}).get("build") or {}).get("patch_length_mm")
                or 96.2
            )
            if resonance_hz and resonance_hz > 0:
                on_target = abs(resonance_hz - f_target_hz) <= max(
                    0.02 * f_target_hz, 1e6
                )
                if on_target:
                    # Resonance is placed: deepen the match with an inset
                    # tap (a plain 50 ohm edge feed on a half-wave patch
                    # sees 150-300 ohm and caps near -8 dB).
                    inset = float(best_overrides.get("inset_mm") or 0.0)
                    proposed = _patch_inset_mm(length_mm, s11_db, inset)
                    if proposed is None or abs(proposed - inset) < 0.05:
                        break
                    best_overrides["inset_mm"] = proposed
                    overrides = dict(best_overrides)
                else:
                    # Patch resonance tracks inversely with the resonant length.
                    proposed = round(length_mm * resonance_hz / f_target_hz, 4)
                    if proposed == length_mm:
                        break
                    best_overrides["length_mm"] = proposed
                    overrides = dict(best_overrides)
        elif strategy == "monopole_length":
            length_mm = float(
                best_overrides.get("length_mm")
                or (3e8 / f_target_hz) * 1000.0 / 4.0
            )
            if resonance_hz and resonance_hz > 0:
                # Monopole resonance tracks inversely with radiator length.
                proposed = round(length_mm * resonance_hz / f_target_hz, 4)
                if proposed <= 0 or proposed == length_mm:
                    break
                best_overrides["length_mm"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "dipole_length":
            length_mm = float(
                best_overrides.get("length_mm")
                or (3e8 / f_target_hz) * 1000.0 / 2.0
            )
            if resonance_hz and resonance_hz > 0:
                # Half-wave dipole resonance tracks inversely with length.
                proposed = round(length_mm * resonance_hz / f_target_hz, 4)
                if proposed <= 0 or proposed == length_mm:
                    break
                best_overrides["length_mm"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "loop_radius":
            radius = float(
                best_overrides.get("radius_mm")
                or (19.9 * (2.4 / (f_target_hz / 1e9)))
            )
            if resonance_hz and resonance_hz > 0:
                # Loop resonance tracks inversely with the loop circumference.
                proposed = round(radius * resonance_hz / f_target_hz, 4)
                if proposed <= 0 or proposed == radius:
                    break
                best_overrides["radius_mm"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "slot_length":
            slot_mm = best_overrides.get("slot_length_mm")
            if slot_mm is None:
                built = ((best or {}).get("build") or {}).get("slot_length_mm")
                # The builder takes the slot length in reference (2.4 GHz)
                # units and scales it, so convert the built value back.
                slot_mm = float(built) * frequency_ghz / 2.4 if built else 60.9
            slot_mm = float(slot_mm)
            if resonance_hz and resonance_hz > 0:
                # Slot resonance tracks inversely with the slot length.
                proposed = round(slot_mm * resonance_hz / f_target_hz, 4)
                if proposed <= 0 or proposed == slot_mm:
                    break
                best_overrides["slot_length_mm"] = proposed
                overrides = dict(best_overrides)
        elif strategy == "geom_scale":
            geom = float(best_overrides.get("geom_scale") or 1.0)
            if resonance_hz and resonance_hz > 0:
                # Wavelength-scaled designs: bigger geometry -> lower
                # resonance, so the scale tracks the measured resonance.
                proposed = round(geom * resonance_hz / f_target_hz, 4)
                if proposed <= 0 or proposed == geom:
                    break
                best_overrides["geom_scale"] = proposed
                overrides = dict(best_overrides)

    best_result = {
        "antenna_type": key,
        "frequency_ghz": frequency_ghz,
        "build": best.get("build") if best else None,
        "simulation": best.get("simulation") if best else {"solved": False},
    }

    best_result["optimization"] = {
        "status": "optimized" if converged else "max_iterations_reached",
        "strategy": strategy,
        "target_s11_db": target_s11_db,
        "converged": converged,
        "iterations": iterations,
    }

    return best_result


def simulate_antenna(
    antenna_type="monopole",
    frequency_ghz=2.4,
    results_dir=None,
    project_path=None,
    port_count=1,
    span_ghz=0.5,
    sweep_count=101,
    solve=True,
    optimize: bool = False,
    target_s11_db: float = -18.0,
    max_optimize_iterations: int = 3,
    **build_kwargs,
):
    """Build an antenna, excite it, solve it and extract the S parameters.

    This is the end-to-end entry point: the geometry generator runs first,
    then the lumped port, the driven modal setup and the frequency sweep are
    created, the model is solved and the S parameters are read back.
    """

    key = str(antenna_type).lower()

    if key not in DESIGN_NAMES:
        raise ValueError(
            f"unknown antenna type '{antenna_type}' "
            f"(expected one of {', '.join(sorted(DESIGN_NAMES))})"
        )

    if optimize and key in OPTIMIZE_STRATEGIES:
        # Auto-tune: every iteration below rebuilds and re-solves with
        # optimize=False, so this cannot recurse. Dispatching before the
        # first build also skips a redundant baseline solve and covers the
        # PyAEDT types, which otherwise return early without optimizing.
        return optimize_antenna(
            antenna_type=key,
            frequency_ghz=frequency_ghz,
            results_dir=results_dir,
            target_s11_db=target_s11_db,
            max_iterations=max(1, int(max_optimize_iterations)),
            **build_kwargs,
        )

    if key == "patch":
        build = create_patch_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "monopole":
        build = create_monopole_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "dipole":
        build = create_dipole_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "bsfa":
        build = create_bsfa_band_stop_filter(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "slot":
        build = create_slot_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "loop":
        build = create_loop_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "horn":
        build = create_horn_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "lpda":
        build = create_lpda_antenna(
            frequency_ghz=frequency_ghz, **build_kwargs
        )
    elif key == "helix":
        build = create_helix_antenna(
            frequency_ghz=frequency_ghz, solve=solve, **build_kwargs
        )
    elif key == "vivaldi":
        build = create_vivaldi_antenna(
            frequency_ghz=frequency_ghz, solve=solve, **build_kwargs
        )
    elif key == "patch_array":
        build = create_patch_array_antenna(
            frequency_ghz=frequency_ghz, solve=solve, **build_kwargs
        )
    elif key == "lowpass":
        build = create_lowpass_filter(
            frequency_ghz=frequency_ghz, solve=solve, **build_kwargs
        )
    elif key == "highpass":
        build = create_highpass_filter(
            frequency_ghz=frequency_ghz, solve=solve, **build_kwargs
        )
    else:
        build = create_yagi_uda_antenna_prototype(
            frequency_ghz=frequency_ghz, **build_kwargs
        )

    # These are built/solved/extracted via PyAEDT (separate instance), so
    # skip the COM-based find/solve/extract flow.
    if key in ("helix", "vivaldi", "patch_array", "lowpass", "highpass"):
        return {
            "antenna_type": key,
            "frequency_ghz": frequency_ghz,
            "build": build,
            "simulation": build.get("simulation", {"solved": solve}),
        }

    # the generators tear COM down when they return, so re-arm it and pick
    # up the design they just created
    pythoncom.CoInitialize()

    app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
    desktop = app.GetAppDesktop()

    project, design = hfss_sim.find_design(DESIGN_NAMES[key], desktop)

    if design is None:
        raise RuntimeError(
            f"could not find the '{DESIGN_NAMES[key]}' design in the session"
        )

    if not results_dir:
        results_dir = os.path.join(DEFAULT_RESULTS_ROOT, key)

    os.makedirs(results_dir, exist_ok=True)

    if key in ("bsfa", "horn", "slot", "loop", "lpda"):
        # These designs already carry a port ("1"), Setup1 and Sweep1, so do
        # not run the lumped-port simulation flow; just solve and extract.
        # so do not run the lumped-port simulation flow; just solve and
        # extract.
        simulation = {
            "setup": "Setup1",
            "sweep": "Sweep1",
            "solved": False,
            "results_dir": results_dir,
        }
        if project_path:
            try:
                os.makedirs(os.path.dirname(project_path), exist_ok=True)
                project.SaveAs(project_path, True)
                simulation["project_path"] = project_path
            except Exception as exc:  # noqa: BLE001
                simulation["project_save_error"] = str(exc)

        if solve:
            hfss_sim.solve_setup(design, "Setup1")
            simulation["solved"] = True
            _sweep = "Sweep" if key == "loop" else "Sweep1"
            solution = f"Setup1 : {_sweep}"
            data = hfss_sim.extract_s_parameters(
                design, solution, results_dir, port_count=port_count
            )
            simulation["s_parameters"] = data
            simulation["summary"] = hfss_sim.summarise_s_parameters(
                data, frequency_hz=frequency_ghz * 1e9
            )
            try:
                simulation["resonance_hz"] = hfss_sim.resonant_frequency(data, "S11")
            except Exception:  # noqa: BLE001
                pass
    else:
        simulation = _run_simulation(
            design,
            project,
            PORT_DEFINITIONS[key],
            frequency_ghz,
            results_dir,
            project_path=project_path,
            port_count=port_count,
            solve=solve,
            span_ghz=span_ghz,
            sweep_count=sweep_count,
        )

    if optimize and key in OPTIMIZE_STRATEGIES:
        # Unreachable in practice (handled before the build above); kept so
        # a future reordering of this function cannot silently drop tuning.
        return optimize_antenna(
            antenna_type=key,
            frequency_ghz=frequency_ghz,
            results_dir=results_dir,
            target_s11_db=target_s11_db,
            max_iterations=max(1, int(max_optimize_iterations)),
            **build_kwargs,
        )

    return {
        "antenna_type": key,
        "frequency_ghz": frequency_ghz,
        "build": build,
        "simulation": simulation,
    }


def create_patch_antenna(
    width_mm=None,
    length_mm=None,
    frequency_ghz=2.4,
    thickness_mm=1.6,
    er=4.4,
    substrate="FR4",
    inset_mm=0.0,
):

    """
    Build the microstrip patch antenna.

    All dimensions are derived from the operating frequency and substrate
    (feed width, feed length, board size, port sheet and air box scale
    together), so the geometry stays valid at any frequency.
    ``inset_mm`` sets the inset-feed tap depth (0 = plain edge feed).

    The implementation lives in tools/patch_builder.py.
    """

    from tools.patch_builder import (
        create_patch_antenna as _create_patch_antenna
    )

    return _create_patch_antenna(
        width_mm=width_mm,
        length_mm=length_mm,
        frequency_ghz=frequency_ghz,
        thickness_mm=thickness_mm,
        er=er,
        substrate=substrate,
        inset_mm=inset_mm,
    )


def create_monopole_antenna(frequency_ghz=2.4, length_mm=None):

    """
    Quarter-wave monopole.

    The radiator length follows lambda0/4 and the ground plane and
    radiation box scale with the wavelength, so the model is valid at any
    frequency. The radiator base offset (1 mm along Z) is the validated
    user-specified geometry.
    """

    pythoncom.CoInitialize()

    try:

        layout = monopole_layout(frequency_ghz)

        if layout["checks"]:
            raise ValueError(
                "inconsistent monopole layout: " + "; ".join(layout["checks"])
            )

        app = win32com.client.Dispatch(
            "Ansoft.ElectronicsDesktop"
        )

        desktop = app.GetAppDesktop()

        project = desktop.NewProject()

        project.InsertDesign(
            "HFSS",
            "MonopoleAntenna",
            "DrivenModal",
            ""
        )

        design = project.SetActiveDesign(
            "MonopoleAntenna"
        )

        editor = design.SetActiveEditor(
            "3D Modeler"
        )

        monopole_length = float(length_mm) if length_mm is not None else layout["monopole_length_mm"]
        monopole_radius = layout["monopole_radius_mm"]
        ground_half = layout["ground_half_mm"]

        #
        # Ground Plane
        #

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"-{ground_half}mm",
                "YStart:=", f"-{ground_half}mm",
                "ZStart:=", "0mm",
                "Width:=", f"{2 * ground_half}mm",
                "Height:=", f"{2 * ground_half}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "GroundPlane"
            ]
        )

        #
        # Monopole Radiator
        #

        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", "1mm",
                "Radius:=", f"{monopole_radius}mm",
                "Height:=", f"{monopole_length}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "Monopole"
            ]
        )

        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "Monopole"
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", "\"pec\"",
                "SolveInside:=", False
            ]
        )

        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "GroundPlane"
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", "\"pec\"",
                "SolveInside:=", False
            ]
        )

        #
        # Port Sheet - feed gap at the base of the radiator
        #

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"-{monopole_radius}mm",
                "YStart:=", "0mm",
                "ZStart:=", "0mm",
                "Width:=", "1mm",
                "Height:=", f"{2 * monopole_radius}mm",
                "WhichAxis:=", "Y"
            ],
            [
                "NAME:Attributes",
                "Name:=", "PortSheet"
            ]
        )

        #
        # Air Box
        #

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{layout['air_x_mm']}mm",
                "YPosition:=", f"{layout['air_y_mm']}mm",
                "ZPosition:=", f"{layout['air_z_mm']}mm",
                "XSize:=", f"{layout['air_size_xy_mm']}mm",
                "YSize:=", f"{layout['air_size_xy_mm']}mm",
                "ZSize:=", f"{layout['air_size_z_mm']}mm"
            ],
            [
                "NAME:Attributes",
                "Name:=", "AirBox"
            ]
        )

        #
        # Radiation Boundary
        #

        boundary_module = design.GetModule(
            "BoundarySetup"
        )

        boundary_module.AssignPerfectE(
            [
                "NAME:PerfE1",
                "Objects:=",
                ["GroundPlane"],
                "InfGroundPlane:=",
                False
            ]
        )

        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=",
                ["AirBox"]
            ]
        )

        return {
            "status": "Monopole geometry created",
            "frequency_ghz": frequency_ghz,
            "monopole_length_mm": monopole_length,
            "monopole_radius_mm": monopole_radius,
            "ground_half_mm": ground_half,
            "lambda0_mm": layout["lambda0_mm"],
            "objects": [
                "GroundPlane",
                "Monopole",
                "PortSheet",
                "AirBox"
            ],
            "boundaries": [
                "PerfE1",
                "Rad1"
            ]
        }

    finally:
        pythoncom.CoUninitialize()


def create_dipole_antenna(frequency_ghz=2.4, length_mm=None):

    """
    Half-wave dipole with a feed gap.

    The radiator length follows lambda0/2 and the radiation box scales with
    the wavelength, so the model is valid at any frequency.
    """

    pythoncom.CoInitialize()

    try:

        layout = dipole_layout(frequency_ghz)

        if layout["checks"]:
            raise ValueError(
                "inconsistent dipole layout: " + "; ".join(layout["checks"])
            )

        app = win32com.client.Dispatch(
            "Ansoft.ElectronicsDesktop"
        )

        desktop = app.GetAppDesktop()

        project = desktop.NewProject()

        project.InsertDesign(
            "HFSS",
            "DipoleAntenna",
            "DrivenModal",
            ""
        )

        design = project.SetActiveDesign(
            "DipoleAntenna"
        )

        editor = design.SetActiveEditor(
            "3D Modeler"
        )

        dipole_length = float(length_mm) if length_mm is not None else layout["dipole_length_mm"]
        dipole_radius = layout["dipole_radius_mm"]
        gap_length = layout["gap_length_mm"]
        gap_radius = layout["gap_radius_mm"]

        #
        # Dipole
        #

        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", f"{-dipole_length / 2}mm",
                "Radius:=", f"{dipole_radius}mm",
                "Height:=", f"{dipole_length}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "Dipole"
            ]
        )

        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "Dipole"
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", "\"pec\"",
                "SolveInside:=", False
            ]
        )

        #
        # Cylindrical Feed Gap
        #

        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", f"{-gap_length / 2}mm",
                "Radius:=", f"{gap_radius}mm",
                "Height:=", f"{gap_length}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "Gap"
            ]
        )

        #
        # Cut Gap But Keep Gap Body
        #

        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Dipole",
                "Tool Parts:=", "Gap"
            ],
            [
                "NAME:SubtractParameters",
                "KeepOriginals:=", True
            ]
        )

        #
        # Port Sheet
        #

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"-{gap_radius}mm",
                "YStart:=", "0mm",
                "ZStart:=", f"-{gap_length / 2}mm",
                "Width:=", f"{gap_length}mm",
                "Height:=", f"{2 * gap_radius}mm",
                "WhichAxis:=", "Y"
            ],
            [
                "NAME:Attributes",
                "Name:=", "PortSheet"
            ]
        )

        #
        # Air Box
        #

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{layout['air_x_mm']}mm",
                "YPosition:=", f"{layout['air_y_mm']}mm",
                "ZPosition:=", f"{layout['air_z_mm']}mm",
                "XSize:=", f"{layout['air_size_xy_mm']}mm",
                "YSize:=", f"{layout['air_size_xy_mm']}mm",
                "ZSize:=", f"{layout['air_size_z_mm']}mm"
            ],
            [
                "NAME:Attributes",
                "Name:=", "AirBox"
            ]
        )

        #
        # Radiation Boundary
        #

        boundary_module = design.GetModule(
            "BoundarySetup"
        )

        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=",
                ["AirBox"]
            ]
        )

        return {
            "status": "Dipole geometry created",
            "frequency_ghz": frequency_ghz,
            "dipole_length_mm": dipole_length,
            "dipole_radius_mm": dipole_radius,
            "gap_length_mm": gap_length,
            "gap_radius_mm": gap_radius,
            "lambda0_mm": layout["lambda0_mm"],
            "objects": [
                "Dipole",
                "Gap",
                "PortSheet",
                "AirBox"
            ],
            "boundaries": [
                "Rad1"
            ]
        }

    finally:
        pythoncom.CoUninitialize()


def create_slot_antenna(frequency_ghz=2.4, use_variables=True,
                        slot_length_mm=None, slot_width_mm=None,
                        feed_width_mm=None, feed_length_mm=None,
                        sweep_start_ghz=None, sweep_stop_ghz=None):
    pythoncom.CoInitialize()
    try:
        # Reference dimensions (2.4 GHz).
        # Tuned: dip -26.6 dB at 2.4 GHz (ls=38, lf=48 native, scaled by
        # 3.85/2.4 = 1.604 to move the mode from 3.85 GHz down to 2.4 GHz).
        Wsub0, Lsub0, h0 = 96.2, 96.2, 2.57
        Ls0, Ws0 = 60.9, 4.0
        Wf0, Lf0 = 4.8, 76.9
        f0 = 2.4
        f_start0, f_stop0 = 1.5, 3.5

        # Tuning overrides (applied to the reference values before scaling).
        if slot_length_mm is not None:
            Ls0 = float(slot_length_mm)
        if slot_width_mm is not None:
            Ws0 = float(slot_width_mm)
        if feed_width_mm is not None:
            Wf0 = float(feed_width_mm)
        if feed_length_mm is not None:
            Lf0 = float(feed_length_mm)

        scale = f0 / frequency_ghz
        Wsub = Wsub0 * scale
        Lsub = Lsub0 * scale
        h = h0 * scale
        Ls = Ls0 * scale
        Ws = Ws0 * scale
        Wf = Wf0 * scale
        Lf = Lf0 * scale
        lam0 = 299.792458 / frequency_ghz
        pad = lam0 / 4.0
        sweep_start = f_start0 * (frequency_ghz / f0)
        sweep_stop = f_stop0 * (frequency_ghz / f0)
        if sweep_start_ghz is not None:
            sweep_start = float(sweep_start_ghz)
        if sweep_stop_ghz is not None:
            sweep_stop = float(sweep_stop_ghz)

        app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
        desktop = app.GetAppDesktop()
        project = desktop.NewProject()
        project.InsertDesign("HFSS", "SlotAntenna", "DrivenModal", "")
        design = project.SetActiveDesign("SlotAntenna")
        editor = design.SetActiveEditor("3D Modeler")

        # Substrate.
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-Wsub/2}mm",
                "YPosition:=", f"{-Lsub/2}mm",
                "ZPosition:=", "0mm",
                "XSize:=", f"{Wsub}mm",
                "YSize:=", f"{Lsub}mm",
                "ZSize:=", f"{h}mm",
            ],
            ["NAME:Attributes", "Name:=", "Substrate"],
        )
        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "Substrate",
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", '"FR4_epoxy"',
                "SolveInside:=", True,
            ],
        )

        # Ground plane on bottom (z=0).
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-Wsub/2}mm",
                "YStart:=", f"{-Lsub/2}mm",
                "ZStart:=", "0mm",
                "Width:=", f"{Wsub}mm",
                "Height:=", f"{Lsub}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Ground"],
        )
        # Slot cut in ground plane (centered, along X).
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-Ls/2}mm",
                "YStart:=", f"{-Ws/2}mm",
                "ZStart:=", "0mm",
                "Width:=", f"{Ls}mm",
                "Height:=", f"{Ws}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Slot"],
        )
        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Ground",
                "Tool Parts:=", "Slot",
            ],
            ["NAME:SubtractParameters", "KeepOriginals:=", False],
        )

        # Feedline on top (z = h), running along Y, crossing the slot.
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-Wf/2}mm",
                "YStart:=", f"{-Lsub/2}mm",
                "ZStart:=", f"{h}mm",
                "Width:=", f"{Wf}mm",
                "Height:=", f"{Lf}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Feedline"],
        )

        for obj in ["Ground", "Feedline"]:
            editor.AssignMaterial(
                [
                    "NAME:Selections",
                    "Selections:=", obj,
                ],
                [
                    "NAME:Attributes",
                    "MaterialValue:=", '"pec"',
                    "SolveInside:=", False,
                ],
            )

        # Port sheet: vertical plane in XZ at y = -Lsub/2, from z=0 to z=h.
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-Wf/2}mm",
                "YStart:=", f"{-Lsub/2}mm",
                "ZStart:=", "0mm",
                "Width:=", f"{h}mm",
                "Height:=", f"{Wf}mm",
                "WhichAxis:=", "Y",
            ],
            ["NAME:Attributes", "Name:=", "Port1"],
        )

        # Air region (radiation boundary), pad on all sides.
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-Wsub/2 - pad}mm",
                "YPosition:=", f"{-Lsub/2 - pad}mm",
                "ZPosition:=", f"{-pad}mm",
                "XSize:=", f"{Wsub + 2*pad}mm",
                "YSize:=", f"{Lsub + 2*pad}mm",
                "ZSize:=", f"{h + 2*pad}mm",
            ],
            ["NAME:Attributes", "Name:=", "Region"],
        )

        boundary_module = design.GetModule("BoundarySetup")
        boundary_module.AssignPerfectE(
            [
                "NAME:PerfE1",
                "Objects:=", ["Ground", "Feedline"],
                "InfGroundPlane:=", False,
            ]
        )
        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=", ["Region"],
            ]
        )

        # Lumped port named "1" on Port1 sheet, integration line along Z.
        face, positions = hfss_sim.sheet_geometry(editor, "Port1")
        boundary_module.AssignLumpedPort(
            [
                "NAME:1",
                "Faces:=", [int(face)],
                "DoDeembed:=", False,
                "RenormalizeAllTerminals:=", True,
                [
                    "NAME:Modes",
                    [
                        "NAME:Mode1",
                        "ModeNum:=", 1,
                        "UseIntLine:=", True,
                        [
                            "NAME:IntLine",
                            "Start:=", [f"0mm", f"{-Lsub/2}mm", "0mm"],
                            "End:=", [f"0mm", f"{-Lsub/2}mm", f"{h}mm"],
                        ],
                        "AlignmentGroup:=", 0,
                        "CharImp:=", "Zpi",
                        "RenormImp:=", "50ohm",
                    ],
                ],
                "ShowReporterFilter:=", False,
                "ReporterFilter:=", [True],
                "Impedance:=", "50ohm",
            ]
        )

        setup = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=frequency_ghz,
            max_delta_s=0.02, max_passes=10,
        )

        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep1",
            start_ghz=sweep_start,
            stop_ghz=sweep_stop,
            count=101,
        )

        return {
            "status": "Slot antenna geometry created",
            "frequency_ghz": frequency_ghz,
            "slot_length_mm": round(Ls, 3),
            "slot_width_mm": round(Ws, 3),
            "port": {"name": "1", "type": "lumped"},
            "setup": "Setup1",
            "sweep": "Sweep1",
            "objects": ["Substrate", "Ground", "Slot", "Feedline", "Port1", "Region"],
        }
    finally:
        pythoncom.CoUninitialize()


def create_loop_antenna(frequency_ghz=2.4, use_variables=True, radius_mm=None):
    pythoncom.CoInitialize()
    try:
        R0, a0, g0 = 19.9, 1.0, 2.0
        f0 = 2.4
        f_start0, f_stop0 = 1.5, 3.5
        Z_PORT = 100

        scale = f0 / frequency_ghz
        # HFSS rejects the lumped-port assignment when coordinates carry
        # full double precision (e.g. -21.990519126885673mm), so keep the
        # radius at sub-micron resolution.
        R = round(float(radius_mm) if radius_mm is not None else R0 * scale, 4)
        a = a0 * scale
        g = g0 * scale
        lam0 = 299.792458 / frequency_ghz
        pad = lam0 / 4.0
        sweep_start = f_start0 * (frequency_ghz / f0)
        sweep_stop = f_stop0 * (frequency_ghz / f0)

        app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
        desktop = app.GetAppDesktop()
        project = desktop.NewProject()
        project.InsertDesign("HFSS", "LoopAntenna", "DrivenModal", "")
        design = project.SetActiveDesign("LoopAntenna")
        editor = design.SetActiveEditor("3D Modeler")

        editor.CreateTorus(
            [
                "NAME:TorusParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", "0mm",
                "MajorRadius:=", f"{R}mm",
                "MinorRadius:=", f"{a}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Wire_Loop"],
        )
        editor.AssignMaterial(
            [
                "NAME:Selections",
                "Selections:=", "Wire_Loop",
            ],
            [
                "NAME:Attributes",
                "MaterialValue:=", '"pec"',
                "SolveInside:=", False,
            ],
        )

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-g/2}mm",
                "YPosition:=", f"{-R - 2*a}mm",
                "ZPosition:=", f"{-2*a}mm",
                "XSize:=", f"{g}mm",
                "YSize:=", f"{4*a}mm",
                "ZSize:=", f"{4*a}mm",
            ],
            ["NAME:Attributes", "Name:=", "Gap_Box"],
        )
        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Wire_Loop",
                "Tool Parts:=", "Gap_Box",
            ],
            ["NAME:SubtractParameters", "KeepOriginals:=", False],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-g/2}mm",
                "YStart:=", f"{-R}mm",
                "ZStart:=", f"{-a}mm",
                "Width:=", f"{2*a}mm",
                "Height:=", f"{g}mm",
                "WhichAxis:=", "Y",
            ],
            ["NAME:Attributes", "Name:=", "Port1"],
        )

        ext = R + a + pad
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-ext}mm",
                "YPosition:=", f"{-ext}mm",
                "ZPosition:=", f"{-ext}mm",
                "XSize:=", f"{2*ext}mm",
                "YSize:=", f"{2*ext}mm",
                "ZSize:=", f"{2*ext}mm",
            ],
            ["NAME:Attributes", "Name:=", "Region"],
        )

        boundary_module = design.GetModule("BoundarySetup")
        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=", ["Region"],
            ]
        )

        port_info = hfss_sim.assign_lumped_port(
            design, name="1", sheet="Port1",
            impedance=Z_PORT, axis="X",
        )

        setup = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=frequency_ghz,
            max_delta_s=0.02, max_passes=10,
        )

        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep",
            start_ghz=sweep_start,
            stop_ghz=sweep_stop,
            count=101,
        )

        return {
            "status": "Loop antenna geometry created",
            "frequency_ghz": frequency_ghz,
            "radius_mm": round(R, 3),
            "wire_mm": round(a, 3),
            "port": port_info,
            "setup": "Setup1",
            "sweep": "Sweep",
            "objects": ["Wire_Loop", "Gap_Box", "Port1", "Region"],
        }
    finally:
        pythoncom.CoUninitialize()


def create_yagi_uda_antenna_prototype(
    frequency_ghz=2.5,
    use_variables=True,
    reflector_length_mm=None,
    driven_length_mm=None,
    director1_length_mm=None,
    director2_length_mm=None,
    director3_length_mm=None,
    reflector_x_mm=None,
    director1_x_mm=None,
    director2_x_mm=None,
    director3_x_mm=None,
    boom_length_mm=None,
):
    pythoncom.CoInitialize()

    try:

        app = win32com.client.Dispatch(
            "Ansoft.ElectronicsDesktop"
        )

        desktop = app.GetAppDesktop()

        project = desktop.NewProject()

        project.InsertDesign(
            "HFSS",
            "YagiUdaPrototype",
            "DrivenModal",
            ""
        )

        design = project.SetActiveDesign(
            "YagiUdaPrototype"
        )

        editor = design.SetActiveEditor(
            "3D Modeler"
        )

        #
        # ==========================================
        # PROVISIONAL PARAMETERS
        # ==========================================
        #

        # Scale every dimension with wavelength so the same prototype can be
        # built at any operating frequency.  The reference design is 2.5 GHz
        # (lambda = 120 mm); all lengths are multiplied by
        # scale = 2.5 / frequency_ghz.
        scale = 2.5 / frequency_ghz

        # Tuning overrides (all in mm at the 2.5 GHz reference): a tuned
        # antenna is produced by passing e.g. reflector_length_mm=59.4,
        # driven_length_mm=56.0, director*_length_mm=..., director*_x_mm=...
        # None -> fall back to the tuned prototype defaults below.
        element_radius = 1.0 * scale

        reflector_length = reflector_length_mm * scale if reflector_length_mm is not None else 59.4 * scale
        driven_length = driven_length_mm * scale if driven_length_mm is not None else 56.0 * scale

        director1_length = director1_length_mm * scale if director1_length_mm is not None else 48.6 * scale
        director2_length = director2_length_mm * scale if director2_length_mm is not None else 46.8 * scale
        director3_length = director3_length_mm * scale if director3_length_mm is not None else 45.0 * scale

        reflector_x = reflector_x_mm * scale if reflector_x_mm is not None else 0.0
        driven_x = 24.0 * scale

        director1_x = director1_x_mm * scale if director1_x_mm is not None else 45.0 * scale
        director2_x = director2_x_mm * scale if director2_x_mm is not None else 72.0 * scale
        director3_x = director3_x_mm * scale if director3_x_mm is not None else 99.0 * scale

        gap_radius = 1.05 * scale
        gap_length = 1.0 * scale

        # The boom must be THINNER than the elements (radius 1.0 mm):
        # with equal radii the two perpendicular cylinders are tangent at
        # two points, and the boolean subtract leaves non-manifold vertices
        # on each director ("Non-manifold vertices found for part ...").
        # 0.6 crosses every intersection transversally, and must not equal
        # gap_length/2 (0.5) or the boom rim would be tangent to the
        # driven element's gap faces (z=+-0.5).
        boom_radius = 0.6 * scale
        boom_length = boom_length_mm * scale if boom_length_mm is not None else 126.0 * scale

        # The boom is SPLIT around the driven element: the rear segment
        # ends at driven_x-1.5 (22.5 mm) and the front segment starts at
        # driven_x+1.5 (25.5 mm), leaving a 3 mm feed window with 0.5 mm
        # of clearance on each side of the element (x in [23, 25]).
        # A continuous boom would run straight through the feed gap and
        # short the two halves of the driven element, and boom/cone
        # material sitting on the PortSheet is what made HFSS reject the
        # port with "Port 1 does not have a solved inside material on
        # either side".
        boom_rear_end = driven_x - 1.5 * scale          # 22.5 * scale
        boom_front_start = driven_x + 1.5 * scale       # 25.5 * scale

        # Port sheet half-width: 0.9 keeps the z=+-gap_length/2 edges
        # inside the driven element's cross-section (element_radius 1.0,
        # so 0.1 mm of margin) while staying clear of both boom ends.
        port_half_width = 0.9 * scale

        # The cone stops at the rear boom end (tip at x=22.5), short of
        # the driven element and of the port window.  Its base stays at
        # x=9 (boom_rear_end - cone_height), exactly as before.
        cone_height = 13.5 * scale
        cone_large_radius = 6.0 * scale
        # Must be clearly < element_radius (1.0): at 1.05 the cone's
        # lateral surface would leave razor slivers after any boolean,
        # and 0.75 stays > boom_radius so the boom hole remains interior
        # to the cone wall.
        cone_small_radius = 0.75 * scale

        #
        # ==========================================
        # STAGE 1 - YAGI ELEMENTS
        # ==========================================
        #

        def make_element(name, xpos, length):

            editor.CreateCylinder(
                [
                    "NAME:CylinderParameters",
                    "XCenter:=", f"{xpos}mm",
                    "YCenter:=", "0mm",
                    "ZCenter:=", f"-{length/2}mm",
                    "Radius:=", f"{element_radius}mm",
                    "Height:=", f"{length}mm",
                    "WhichAxis:=", "Z"
                ],
                [
                    "NAME:Attributes",
                    "Name:=", name
                ]
            )

        make_element(
            "Reflector",
            reflector_x,
            reflector_length
        )

        make_element(
            "DrivenElement",
            driven_x,
            driven_length
        )

        make_element(
            "Director1",
            director1_x,
            director1_length
        )

        make_element(
            "Director2",
            director2_x,
            director2_length
        )

        make_element(
            "Director3",
            director3_x,
            director3_length
        )

        #
        # ==========================================
        # STAGE 2 - FEED GEOMETRY
        # ==========================================
        #

        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", f"{driven_x}mm",
                "YCenter:=", "0mm",
                "ZCenter:=", f"-{gap_length/2}mm",
                "Radius:=", f"{gap_radius}mm",
                "Height:=", f"{gap_length}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "FeedGap"
            ]
        )

        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "DrivenElement",
                "Tool Parts:=", "FeedGap"
            ],
            [
                "NAME:SubtractParameters",
                "KeepOriginals:=", False
            ]
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,

                "XStart:=", f"{driven_x-port_half_width}mm",
                "YStart:=", "0mm",
                "ZStart:=", f"-{gap_length/2}mm",

                # WhichAxis Y: Width runs along Z, Height along X
                # (same convention as the working dipole sheet above).
                "Width:=", f"{gap_length}mm",
                "Height:=", f"{2*port_half_width}mm",

                "WhichAxis:=", "Y"
            ],
            [
                "NAME:Attributes",
                "Name:=", "PortSheet"
            ]
        )

        #
        # ==========================================
        # STAGE 3 - BOOM
        # ==========================================
        #

        # rear boom segment: x in [0, boom_rear_end]
        # NOTE: CreateCylinder's XCenter is the center of the BASE circle,
        # and the cylinder extends Height along +X from there (verified by
        # probing HFSS: center-as-geometric-midpoint put the segment at
        # [11.25, 33.75], burying the PortSheet again).
        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", "0mm",
                "Radius:=", f"{boom_radius}mm",
                "Height:=", f"{boom_rear_end}mm",
                "WhichAxis:=", "X"
            ],
            [
                "NAME:Attributes",
                "Name:=", "Boom"
            ]
        )

        # front boom segment: x in [boom_front_start, boom_length]
        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", f"{boom_front_start}mm",
                "YCenter:=", "0mm",
                "ZCenter:=", "0mm",
                "Radius:=", f"{boom_radius}mm",
                "Height:=", f"{boom_length - boom_front_start}mm",
                "WhichAxis:=", "X"
            ],
            [
                "NAME:Attributes",
                "Name:=", "BoomFront"
            ]
        )

        #
        # ==========================================
        # STAGE 4 - FEED CONE
        # ==========================================
        #

        editor.CreateCone(
            [
                "NAME:ConeParameters",

                "XCenter:=", f"{boom_rear_end - cone_height}mm",
                "YCenter:=", "0mm",
                "ZCenter:=", "0mm",

                "WhichAxis:=", "X",

                "BottomRadius:=", f"{cone_large_radius}mm",
                "TopRadius:=", f"{cone_small_radius}mm",
                "Height:=", f"{cone_height}mm"
            ],
            [
                "NAME:Attributes",
                "Name:=", "FeedCone"
            ]
        )

        #
        # AIR BOX
        #

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-80*scale}mm",
                "YPosition:=", f"{-100*scale}mm",
                "ZPosition:=", f"{-100*scale}mm",
                "XSize:=", f"{220*scale}mm",
                "YSize:=", f"{200*scale}mm",
                "ZSize:=", f"{200*scale}mm"
            ],
            [
                "NAME:Attributes",
                "Name:=", "AirBox"
            ]
        )

        #
        # Assign PEC material to each conductor.
        #
        for _obj in ["Reflector", "DrivenElement", "Director1", "Director2", "Director3", "Boom", "BoomFront", "FeedCone"]:
            editor.AssignMaterial(
                [
                    "NAME:Selections",
                    "Selections:=", _obj
                ],
                [
                    "NAME:Attributes",
                    "MaterialValue:=", "\"pec\"",
                    "SolveInside:=", False
                ]
            )

        #
        #
        # Subtract the boom from the solids it passes through so that the
        # solids no longer intersect.  The boom is now two segments, so
        # each blank is cut by the segment it actually crosses:
        #   - Reflector (x=0) and FeedCone (x in [9, 22.5]) -> rear Boom
        #   - Directors (x >= 42) -> BoomFront (x in [25.5, 100])
        #   - DrivenElement (x in [23, 25]) touches NEITHER segment
        #     (window is x in [22.5, 25.5]), so it needs no subtract.
        #   - The cone tip (x=22.5) no longer reaches the driven element,
        #     so the old FeedCone-DrivenElement subtract is unnecessary.
        #
        # KeepOriginals must be True here: the boom is the tool part of
        # every subtraction, and with False HFSS consumes it after the
        # first iteration so the rest fail with a COM error.
        for _obj, _tool in [
            ("Reflector", "Boom"),
            ("FeedCone", "Boom"),
            ("Director1", "BoomFront"),
            ("Director2", "BoomFront"),
            ("Director3", "BoomFront"),
        ]:
            editor.Subtract(
                [
                    "NAME:Selections",
                    "Blank Parts:=", _obj,
                    "Tool Parts:=", _tool
                ],
                [
                    "NAME:SubtractParameters",
                    "KeepOriginals:=", True
                ]
            )

        #
        # RADIATION BOUNDARY
        #

        boundary_module = design.GetModule(
            "BoundarySetup"
        )

        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=",
                ["AirBox"]
            ]
        )

        #
        # ==========================================
        # EXCITATION + ANALYSIS SETUP
        # ==========================================
        #
        # Created here as well so the project can be solved directly from
        # the UI ("An excitation must be defined ...", "No solution setups
        # have been created").  /hfss/simulate reuses these instead of
        # creating duplicates.
        #

        port_info = hfss_sim.assign_lumped_port(
            design,
            name="LumpedPort1",
            sheet="PortSheet",
            impedance=50,
            axis="Z",
        )

        setup_info = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=frequency_ghz
        )

        # Keep a 0.5 GHz span at 2.5 GHz (unchanged behaviour) and scale the
        # sweep window with frequency so the band stays ~20 % of f0.
        sweep_span = max(0.5, 0.2 * frequency_ghz)
        window = hfss_sim.default_sweep(frequency_ghz, span_ghz=sweep_span)

        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep1",
            start_ghz=window["start_ghz"],
            stop_ghz=window["stop_ghz"],
            count=window["count"],
        )

        return {
            "status": "Yagi-Uda prototype geometry created",
            "frequency_ghz": frequency_ghz,
            "note": "Prototype dimensions scale with frequency (reference 2.5 GHz) and are assumed; tune for best match.",
            "port": port_info,
            "setup": setup_info["setup"],
            "sweep": sweep_info["sweep"],
            "objects": [
                "Reflector",
                "DrivenElement",
                "PortSheet",
                "Director1",
                "Director2",
                "Director3",
                "Boom",
                "BoomFront",
                "FeedCone",
                "AirBox"
            ]
        }

    finally:
        pythoncom.CoUninitialize()
def create_horn_antenna(frequency_ghz=10.0, use_variables=True, geom_scale=1.0):
    pythoncom.CoInitialize()
    try:
        a0, b0, Lw0 = 22.86, 10.16, 30.0
        A0, B0, Lh0 = 133.86, 91.0, 154.4
        f0 = 10.0
        f_start0, f_stop0 = 8.2, 12.4

        # geom_scale lets the optimizer stretch/shrink the whole (wavelength-
        # scaled) horn while the sweep window stays centred on frequency_ghz.
        scale = f0 / frequency_ghz * float(geom_scale)
        a = a0 * scale
        b = b0 * scale
        Lw = Lw0 * scale
        A = A0 * scale
        B = B0 * scale
        Lh = Lh0 * scale
        lam0 = 299.792458 / frequency_ghz
        pad = lam0 / 4.0
        sweep_start = f_start0 * (frequency_ghz / f0)
        sweep_stop = f_stop0 * (frequency_ghz / f0)

        app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
        desktop = app.GetAppDesktop()
        project = desktop.NewProject()
        project.InsertDesign("HFSS", "HornAntenna", "DrivenModal", "")
        design = project.SetActiveDesign("HornAntenna")
        editor = design.SetActiveEditor("3D Modeler")

        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-a/2}mm",
                "YPosition:=", f"{-b/2}mm",
                "ZPosition:=", "0mm",
                "XSize:=", f"{a}mm",
                "YSize:=", f"{b}mm",
                "ZSize:=", f"{Lw}mm",
            ],
            ["NAME:Attributes", "Name:=", "Waveguide"],
        )

        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-a/2}mm",
                "YStart:=", f"{-b/2}mm",
                "ZStart:=", f"{Lw}mm",
                "Width:=", f"{a}mm",
                "Height:=", f"{b}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Flare"],
        )
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{-A/2}mm",
                "YStart:=", f"{-B/2}mm",
                "ZStart:=", f"{Lw + Lh}mm",
                "Width:=", f"{A}mm",
                "Height:=", f"{B}mm",
                "WhichAxis:=", "Z",
            ],
            ["NAME:Attributes", "Name:=", "Aperture"],
        )

        editor.Connect(["NAME:Selections", "Selections:=", "Flare,Aperture"])

        editor.Unite(
            [
                "NAME:Selections",
                "Selections:=", "Waveguide,Flare",
            ],
            ["NAME:UniteParameters", "KeepOriginals:=", False],
        )

        region_x0 = -A/2 - pad
        region_x1 = A/2 + pad
        region_y0 = -B/2 - pad
        region_y1 = B/2 + pad
        region_z0 = 0.0
        region_z1 = Lw + Lh + pad
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{region_x0}mm",
                "YPosition:=", f"{region_y0}mm",
                "ZPosition:=", f"{region_z0}mm",
                "XSize:=", f"{region_x1 - region_x0}mm",
                "YSize:=", f"{region_y1 - region_y0}mm",
                "ZSize:=", f"{region_z1 - region_z0}mm",
            ],
            ["NAME:Attributes", "Name:=", "Region"],
        )

        horn_faces = list(editor.GetFaceIDs("Waveguide"))
        bottom_face = None
        wall_faces = []
        for fid in horn_faces:
            cx, cy, cz = editor.GetFaceCenter(fid)
            cz = float(cz)
            if abs(cz - 0.0) < 1e-6:
                bottom_face = fid
            elif abs(cz - (Lw + Lh)) < 1e-6:
                pass
            else:
                wall_faces.append(fid)

        boundary_module = design.GetModule("BoundarySetup")
        if wall_faces:
            boundary_module.AssignPerfectE(
                [
                    "NAME:Horn_walls",
                    "Faces:=", [int(f) for f in wall_faces],
                    "InfGroundPlane:=", False,
                ]
            )

        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=", ["Region"],
            ]
        )

        boundary_module.AssignWavePort(
            [
                "NAME:1",
                "Faces:=", [int(bottom_face)],
                "NumModes:=", 1,
                "RenormalizeAllTerminals:=", True,
                "DoDeembed:=", False,
                [
                    "NAME:Modes",
                    [
                        "NAME:Mode1",
                        "ModeNum:=", 1,
                        "UseIntLine:=", True,
                        [
                            "NAME:IntLine",
                            "Start:=", [f"0mm", f"{-b/2}mm", "0mm"],
                            "End:=", [f"0mm", f"{b/2}mm", "0mm"],
                        ],
                        "AlignmentGroup:=", 0,
                    ],
                ],
                "ShowReporterFilter:=", False,
                "ReporterFilter:=", [True],
            ]
        )

        setup = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=frequency_ghz,
            max_delta_s=0.02, max_passes=10,
        )

        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep1",
            start_ghz=sweep_start,
            stop_ghz=sweep_stop,
            count=101,
        )

        return {
            "status": "Horn antenna geometry created",
            "frequency_ghz": frequency_ghz,
            "geom_scale": round(float(geom_scale), 4),
            "preset": "xband",
            "port": {"name": "1", "type": "wave"},
            "setup": "Setup1",
            "sweep": "Sweep1",
            "objects": ["Waveguide", "Flare", "Region"],
        }
    finally:
        pythoncom.CoUninitialize()

def create_lpda_antenna(
    frequency_ghz=2.0,
    use_variables=True,
    element_scale=1.43,
    sweep_start_ghz=None,
    sweep_stop_ghz=None,
):
    pythoncom.CoInitialize()
    try:
        tau, sigma = 0.88, 0.16
        h1, a1 = 75.0, 1.5
        N_ELEMENTS = 10
        boom_sep = 4.0
        boom_r = 1.0
        port_len = 2.0
        Z_PORT = 100
        f_geom0 = 1.0                    # geometry scale reference (GHz)
        f_band0, f_band1 = 1.5, 3.5     # sweep band at ref 2.4 GHz
        band_ref_ghz = 2.4

        # Tuning provenance: the reference geometry (scale 1/2.4) has its
        # deepest dip at 3.65 GHz; iterated element_scale (multiplies every
        # length - pec/vacuum model is scale-invariant) landed the dip at
        # 2.40 GHz: 1.5208 -> 2.20, 1.3941 -> 2.50, 1.45218 -> 2.32,
        # 1.43 -> 2.40 with S11 = -33.4 dB at 2.4 GHz.
        scale = element_scale * f_geom0 / frequency_ghz
        tau_s = tau
        sigma_s = sigma
        h1s = h1 * scale
        a1s = a1 * scale
        boom_sep_s = boom_sep * scale
        boom_r_s = boom_r * scale
        port_len_s = port_len * scale
        zb = boom_sep_s / 2.0

        # Element parameters.
        elements = []
        y = 0.0
        for n in range(1, N_ELEMENTS + 1):
            hl = h1s * (tau_s ** (n - 1))
            an = a1s * (tau_s ** (n - 1))
            elements.append((n, hl, y, an))
            y += 4 * sigma_s * hl
        y_last = elements[-1][2]
        y_end = y_last + 2 * boom_r_s + port_len_s

        # Region padding = lambda/2 at the design frequency, scaled with
        # the geometry so the air box stays electrically identical for any
        # element_scale.
        pad = (299.792458 / frequency_ghz) / 2.0 * element_scale
        # Default sweep band [1.5, 3.5] GHz referenced to 2.4 GHz: centred
        # on the tuned dip with both skirts visible (mirrors the slot's
        # default band).
        f_low = f_band0 * (frequency_ghz / band_ref_ghz)
        f_high = f_band1 * (frequency_ghz / band_ref_ghz)
        # Optional sweep-range overrides (used for wide-band diagnostics
        # that look for the real mode outside the default range).
        if sweep_start_ghz is not None:
            f_low = float(sweep_start_ghz)
        if sweep_stop_ghz is not None:
            f_high = float(sweep_stop_ghz)
        if f_high <= f_low:
            raise ValueError(
                f"sweep range invalid: stop ({f_high}) must exceed start ({f_low})"
            )
        # Adaptive solve frequency = center of the sweep band, so the mesh
        # is densest where S11 is evaluated (the resonance).  This is what
        # removed the run-to-run jitter of the tuning iterations.
        f_solve = 0.5 * (f_low + f_high)

        app = win32com.client.Dispatch("Ansoft.ElectronicsDesktop")
        desktop = app.GetAppDesktop()
        project = desktop.NewProject()
        project.InsertDesign("HFSS", "LPDAAntenna", "DrivenModal", "")
        design = project.SetActiveDesign("LPDAAntenna")
        editor = design.SetActiveEditor("3D Modeler")

        # Booms (cylinders along Y).
        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", f"{zb}mm",
                "Radius:=", f"{boom_r_s}mm",
                "Height:=", f"{y_end}mm",
                "WhichAxis:=", "Y",
            ],
            ["NAME:Attributes", "Name:=", "Boom_Top"],
        )
        editor.CreateCylinder(
            [
                "NAME:CylinderParameters",
                "XCenter:=", "0mm",
                "YCenter:=", "0mm",
                "ZCenter:=", f"{-zb}mm",
                "Radius:=", f"{boom_r_s}mm",
                "Height:=", f"{y_end}mm",
                "WhichAxis:=", "Y",
            ],
            ["NAME:Attributes", "Name:=", "Boom_Bottom"],
        )

        top_parts = ["Boom_Top"]
        bot_parts = ["Boom_Bottom"]
        for n, hl, yn, an in elements:
            pos_on_top = (n % 2 == 1)
            z_pos = zb if pos_on_top else -zb
            z_neg = -zb if pos_on_top else zb
            # +X arm
            editor.CreateCylinder(
                [
                    "NAME:CylinderParameters",
                    "XCenter:=", "0mm",
                    "YCenter:=", f"{yn}mm",
                    "ZCenter:=", f"{z_pos}mm",
                    "Radius:=", f"{an}mm",
                    "Height:=", f"{hl}mm",
                    "WhichAxis:=", "X",
                ],
                ["NAME:Attributes", "Name:=", f"Arm{n}_pos"],
            )
            # -X arm
            editor.CreateCylinder(
                [
                    "NAME:CylinderParameters",
                    "XCenter:=", f"{-hl}mm",
                    "YCenter:=", f"{yn}mm",
                    "ZCenter:=", f"{z_neg}mm",
                    "Radius:=", f"{an}mm",
                    "Height:=", f"{hl}mm",
                    "WhichAxis:=", "X",
                ],
                ["NAME:Attributes", "Name:=", f"Arm{n}_neg"],
            )
            if pos_on_top:
                top_parts.append(f"Arm{n}_pos")
                bot_parts.append(f"Arm{n}_neg")
            else:
                bot_parts.append(f"Arm{n}_pos")
                top_parts.append(f"Arm{n}_neg")

        # Unite into two solids.
        editor.Unite(
            [
                "NAME:Selections",
                "Selections:=", ",".join(top_parts),
            ],
            ["NAME:UniteParameters", "KeepOriginals:=", False],
        )
        editor.Unite(
            [
                "NAME:Selections",
                "Selections:=", ",".join(bot_parts),
            ],
            ["NAME:UniteParameters", "KeepOriginals:=", False],
        )

        # Rename: united solid keeps first name (Boom_Top / Boom_Bottom). Rename via editor? 
        # COM: RenameObject? Use ChangeProperty? Simpler: leave as Boom_Top/Boom_Bottom.

        # Assign PEC material.
        for obj in ["Boom_Top", "Boom_Bottom"]:
            editor.AssignMaterial(
                [
                    "NAME:Selections",
                    "Selections:=", obj,
                ],
                [
                    "NAME:Attributes",
                    "MaterialValue:=", '"pec"',
                    "SolveInside:=", False,
                ],
            )

        # Port sheet: rectangle in YZ plane at x=0, y = y_end - port_len.
        gap_z = boom_sep_s - 2 * boom_r_s
        y_port0 = y_end - port_len_s
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", "0mm",
                "YStart:=", f"{y_port0}mm",
                "ZStart:=", f"{-gap_z/2}mm",
                "Width:=", f"{port_len_s}mm",
                "Height:=", f"{gap_z}mm",
                "WhichAxis:=", "X",
            ],
            ["NAME:Attributes", "Name:=", "Port1"],
        )

        # Air region.
        ext_x = h1s + pad
        ext_y = y_end + pad
        ext_z = zb + a1s + pad
        editor.CreateBox(
            [
                "NAME:BoxParameters",
                "XPosition:=", f"{-ext_x}mm",
                "YPosition:=", f"{-pad}mm",
                "ZPosition:=", f"{-ext_z}mm",
                "XSize:=", f"{2*ext_x}mm",
                "YSize:=", f"{y_end + 2*pad}mm",
                "ZSize:=", f"{2*ext_z}mm",
            ],
            ["NAME:Attributes", "Name:=", "Region"],
        )

        boundary_module = design.GetModule("BoundarySetup")
        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=", ["Region"],
            ]
        )

        # Lumped port on Port1, integration line along Z.
        port_info = hfss_sim.assign_lumped_port(
            design, name="LumpedPort1", sheet="Port1",
            impedance=Z_PORT, axis="Z",
        )

        setup = hfss_sim.create_driven_setup(
            design, "Setup1", frequency_ghz=f_solve,
            max_delta_s=0.02, max_passes=10,
        )

        # Sweep MUST be named "Sweep1": simulate_antenna extracts
        # "Setup1 : Sweep1" for the lpda key (only loop uses "Sweep").
        sweep_info = hfss_sim.create_frequency_sweep(
            design,
            "Setup1",
            "Sweep1",
            start_ghz=f_low,
            stop_ghz=f_high,
            count=101,
        )

        return {
            "status": "LPDA geometry created",
            "frequency_ghz": frequency_ghz,
            "elements": N_ELEMENTS,
            "element_scale": element_scale,
            "sweep_range_ghz": [f_low, f_high],
            "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
            "setup": "Setup1",
            "sweep": "Sweep1",
            "objects": ["LPDA_Top", "LPDA_Bottom", "Port1", "Region"],
        }
    finally:
        pythoncom.CoUninitialize()

def create_helix_antenna(
    frequency_ghz=2.4, solve=False, use_variables=True, geom_scale=1.0
):
    from pyaedt import Hfss

    _patch_pyaedt_error_reporting()
    import os

    f0 = 2.4
    # geom_scale stretches/shrinks the whole helix while the sweep window
    # stays centred on frequency_ghz (it is the optimizer's tuning knob).
    scale = f0 / frequency_ghz * float(geom_scale)
    lam0 = 299.792458 / frequency_ghz
    D = (299.792458 / f0) / 3.141592653589793 * scale   # helix diameter
    S = 0.25 * (299.792458 / f0) * scale                  # pitch
    N = 6
    a = 1.5 * scale                                     # wire radius
    G_R = 50.0 * scale                                  # ground disk radius
    G_T = 1.0 * scale                                   # ground disk thickness
    gap = 2.0 * scale                                   # feed gap
    Z_PORT = 140
    WIRE_MATERIAL = "pec"
    f_start = 1.8 * (frequency_ghz / f0)
    f_stop = 3.2 * (frequency_ghz / f0)
    f_solve = frequency_ghz
    pad = lam0 / 4.0
    z0 = gap + a

    hfss = Hfss(
        project="HelixAntenna",
        design="Helix",
        solution_type="Modal",
        non_graphical=False,
        new_desktop=True,
    )
    _reset_pyaedt_design(hfss)
    modeler = hfss.modeler
    modeler.model_units = "mm"

    hfss["D"] = f"{D:.4f}mm"
    hfss["S"] = f"{S:.4f}mm"
    hfss["a"] = f"{a}mm"
    hfss["f0"] = f"{frequency_ghz}GHz"

    # Ground disk (top face at z=0).
    ground = modeler.create_cylinder(
        orientation="Z",
        origin=[0, 0, -G_T],
        radius=G_R,
        height=G_T,
        name="Ground",
        material="pec",
    )

    # Helix wire profile (circle in XZ plane).
    profile = modeler.create_circle(
        orientation="ZX",
        origin=[D / 2, 0, z0],
        radius=a,
        name="Helix",
        material=WIRE_MATERIAL,
    )
    # Create the helix by sweeping the profile around Z.
    try:
        modeler.create_helix(
            assignment=profile.name,
            origin=[0, 0, 0],
            x_start_dir=0, y_start_dir=0, z_start_dir=1,
            turns=N, right_hand=True, thread=S,
        )
    except Exception as e:
        # Fallback: if create_helix unavailable, build as polyline + sweep (best effort)
        raise RuntimeError(f"create_helix failed: {e}")

    helix = modeler["Helix"]

    # Feed post.
    post = modeler.create_cylinder(
        orientation="Z",
        origin=[D / 2, 0, gap],
        radius=a,
        height=z0 - gap,
        name="Feed_post",
        material=WIRE_MATERIAL,
    )
    united = modeler.unite(["Helix", "Feed_post"])
    helix = modeler[united]
    helix.name = "Helix"

    # Port sheet.
    port_origin = [D / 2 - a, 0, 0]
    port = modeler.create_rectangle(
        orientation="ZX", origin=port_origin, sizes=[gap, 2 * a], name="Port1"
    )
    bb = port.bounding_box
    if abs((bb[3] - bb[0]) - 2 * a) > 1e-6 or abs((bb[5] - bb[2]) - gap) > 1e-6:
        port.delete()
        port = modeler.create_rectangle(
            orientation="ZX", origin=port_origin, sizes=[2 * a, gap], name="Port1"
        )

    # Air region.
    region = modeler.create_region(
        pad_value=[pad] * 6,
        pad_type="Absolute Offset",
        name="Region",
    )

    # Boundaries.
    hfss.assign_radiation_boundary_to_objects("Region", name="Rad1")
    hfss.lumped_port(
        assignment="Port1",
        integration_line=[[D / 2, 0, 0], [D / 2, 0, gap]],
        impedance=Z_PORT,
        name="1",
        renormalize=True,
    )

    # Setup.
    setup = hfss.create_setup("Setup1")
    setup.props["Frequency"] = f"{f_solve}GHz"
    setup.props["MaximumPasses"] = 10
    setup.props["MinimumPasses"] = 2
    setup.props["MaxDeltaS"] = 0.02
    setup.props["BasisOrder"] = 1
    setup.update()
    setup.create_linear_step_sweep(
        unit="GHz",
        name="Sweep",
        start_frequency=f_start,
        stop_frequency=f_stop,
        step_size=0.05,
        sweep_type="Fast",
        save_fields=False,
    )

    hfss.save_project()

    result = {
        "status": "Helix antenna geometry created",
        "frequency_ghz": frequency_ghz,
        "geom_scale": round(float(geom_scale), 4),
        "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
        "setup": "Setup1",
        "sweep": "Sweep",
        "objects": ["Ground", "Helix", "Feed_post", "Port1", "Region"],
    }

    if solve:
        hfss.analyze()
        try:
            data = _pyaedt_extract_s11(hfss, "Setup1", "Sweep")
            result["simulation"] = {
                "solved": True,
                "s_parameters": data,
                "summary": hfss_sim.summarise_s_parameters(
                    data, frequency_hz=frequency_ghz * 1e9
                ),
                "resonance_hz": hfss_sim.resonant_frequency(data, "S11"),
            }
        except Exception as e:
            result["simulation"] = {"solved": True, "extract_error": str(e)}

    _keep_pyaedt(hfss)
    return result

def create_vivaldi_antenna(
    frequency_ghz=6.5, solve=False, use_variables=True, geom_scale=1.0
):
    import math
    from pyaedt import Hfss

    _patch_pyaedt_error_reporting()

    f0 = 6.5
    # geom_scale is the optimizer's tuning knob: it scales the geometry (the
    # taper's exponential rate R_in/R_out divides by the same scale, so the
    # outline stays shape-similar) while the sweep stays on frequency_ghz.
    scale = f0 / frequency_ghz * float(geom_scale)
    W_sub0, L_sub0, h0 = 50.0, 65.0, 1.6
    Wf0 = 3.0
    L_taper0 = 50.0
    W_mouth0 = 44.0
    R_in0 = 0.053
    R_out0 = 0.02
    N_PTS = 41
    Z_PORT = 50
    f_low0, f_high0 = 3.0, 10.0
    f_solve0 = 6.5

    W_sub = W_sub0 * scale
    L_sub = L_sub0 * scale
    h = h0 * scale
    Wf = Wf0 * scale
    L_taper = L_taper0 * scale
    W_mouth = W_mouth0 * scale
    R_in = R_in0 / scale
    R_out = R_out0 / scale
    f_low = f_low0 * (frequency_ghz / f0)
    f_high = f_high0 * (frequency_ghz / f0)
    f_solve = frequency_ghz
    x0 = Wf / 2
    xm = W_mouth / 2
    xe = W_sub / 2
    y0 = L_sub - L_taper
    lam_low = 299.792458 / f_low
    pad = lam_low / 4.0

    def x_inner(t):
        return -x0 + (xm + x0) * (math.exp(R_in * t) - 1) / (math.exp(R_in * L_taper) - 1)

    def x_outer(t):
        return x0 + (xe - x0) * (math.exp(R_out * t) - 1) / (math.exp(R_out * L_taper) - 1)

    ts = [L_taper * i / (N_PTS - 1) for i in range(N_PTS)]

    def outline(z, mirror):
        s = -1.0 if mirror else 1.0
        pts = [[-x0 * s, 0, z], [x0 * s, 0, z]]
        pts += [[x_outer(t) * s, y0 + t, z] for t in ts]
        pts += [[x_inner(t) * s, y0 + t, z] for t in reversed(ts)]
        return pts

    hfss = Hfss(
        project="VivaldiAntenna",
        design="Vivaldi",
        solution_type="Modal",
        non_graphical=False,
        new_desktop=True,
    )
    _reset_pyaedt_design(hfss)
    modeler = hfss.modeler
    modeler.model_units = "mm"

    hfss["h"] = f"{h}mm"
    hfss["Wf"] = f"{Wf}mm"

    substrate = modeler.create_box(
        origin=[-W_sub / 2, 0, 0],
        sizes=[W_sub, L_sub, h],
        name="Substrate",
        material="FR4_epoxy",
    )

    top = modeler.create_polyline(
        outline(h, mirror=False),
        cover_surface=True,
        close_surface=True,
        name="Top_Conductor",
    )
    bottom = modeler.create_polyline(
        outline(0.0, mirror=True),
        cover_surface=True,
        close_surface=True,
        name="Bottom_Conductor",
    )

    hfss.assign_perfecte_to_sheets(["Top_Conductor", "Bottom_Conductor"], name="PerfE1")

    # Port sheet.
    port_origin = [-x0, 0, 0]
    port = modeler.create_rectangle(
        orientation="ZX", origin=port_origin, sizes=[h, Wf], name="Port1"
    )
    bb = port.bounding_box
    if abs((bb[3] - bb[0]) - Wf) > 1e-6 or abs((bb[5] - bb[2]) - h) > 1e-6:
        port.delete()
        port = modeler.create_rectangle(
            orientation="ZX", origin=port_origin, sizes=[Wf, h], name="Port1"
        )

    # Air region.
    region = modeler.create_region(
        pad_value=[pad] * 6,
        pad_type="Absolute Offset",
        name="Region",
    )

    hfss.assign_radiation_boundary_to_objects("Region", name="Rad1")
    hfss.lumped_port(
        assignment="Port1",
        integration_line=[[0, 0, 0], [0, 0, h]],
        impedance=Z_PORT,
        name="1",
        renormalize=True,
    )

    setup = hfss.create_setup("Setup1")
    setup.props["Frequency"] = f"{f_solve}GHz"
    setup.props["MaximumPasses"] = 10
    setup.props["MinimumPasses"] = 2
    setup.props["MaxDeltaS"] = 0.02
    setup.props["BasisOrder"] = 1
    setup.update()
    setup.create_linear_step_sweep(
        unit="GHz",
        name="Sweep",
        start_frequency=f_low,
        stop_frequency=f_high,
        step_size=0.05,
        sweep_type="Fast",
        save_fields=False,
    )

    hfss.save_project()

    result = {
        "status": "Vivaldi antenna geometry created",
        "frequency_ghz": frequency_ghz,
        "geom_scale": round(float(geom_scale), 4),
        "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
        "setup": "Setup1",
        "sweep": "Sweep",
        "objects": ["Substrate", "Top_Conductor", "Bottom_Conductor", "Port1", "Region"],
    }

    if solve:
        hfss.analyze()
        try:
            data = _pyaedt_extract_s11(hfss, "Setup1", "Sweep")
            result["simulation"] = {
                "solved": True,
                "s_parameters": data,
                "summary": hfss_sim.summarise_s_parameters(
                    data, frequency_hz=frequency_ghz * 1e9
                ),
                "resonance_hz": hfss_sim.resonant_frequency(data, "S11"),
            }
        except Exception as e:
            result["simulation"] = {"solved": True, "extract_error": str(e)}

    _keep_pyaedt(hfss)
    return result

def create_patch_array_antenna(
    frequency_ghz=2.4, solve=False, use_variables=True, geom_scale=1.0
):
    from pyaedt import Hfss

    _patch_pyaedt_error_reporting()

    f0 = 2.4
    # geom_scale is the optimizer's tuning knob (wavelength-scaled layout).
    scale = f0 / frequency_ghz * float(geom_scale)
    W_sub0, L_sub0, h0 = 140.0, 80.0, 1.6
    Wp0, Lp0 = 38.0, 29.4
    d0 = 70.0
    Wf0, Lf50_0 = 3.0, 10.0
    Wq0, Lq0 = 1.6, 17.2
    Wb0 = 0.7
    S_STUB0 = 4.0
    Z_PORT = 50
    f_start0, f_stop0 = 2.0, 2.8

    W_sub = W_sub0 * scale
    L_sub = L_sub0 * scale
    h = h0 * scale
    Wp = Wp0 * scale
    Lp = Lp0 * scale
    d = d0 * scale
    Wf = Wf0 * scale
    Lf50 = Lf50_0 * scale
    Wq = Wq0 * scale
    Lq = Lq0 * scale
    Wb = Wb0 * scale
    S_STUB = S_STUB0 * scale
    f_start = f_start0 * (frequency_ghz / f0)
    f_stop = f_stop0 * (frequency_ghz / f0)
    f_solve = frequency_ghz
    pad = (299.792458 / f0) / 4 * scale

    y_in = -L_sub / 2
    y_q0 = y_in + Lf50
    y_j = y_q0 + Lq
    y_pb = y_j + S_STUB
    xc = d / 2

    hfss = Hfss(
        project="PatchArrayAntenna",
        design="PatchArray",
        solution_type="Modal",
        non_graphical=False,
        new_desktop=True,
    )
    _reset_pyaedt_design(hfss)
    modeler = hfss.modeler
    modeler.model_units = "mm"

    hfss["h"] = f"{h}mm"
    hfss["f0"] = f"{frequency_ghz}GHz"
    hfss["S_stub"] = f"{S_STUB}mm"

    substrate = modeler.create_box(
        origin=[-W_sub / 2, -L_sub / 2, 0],
        sizes=[W_sub, L_sub, h],
        name="Substrate",
        material="FR4_epoxy",
    )

    ground = modeler.create_rectangle(
        orientation="XY",
        origin=[-W_sub / 2, -L_sub / 2, 0],
        sizes=[W_sub, L_sub],
        name="Ground",
    )

    z = h
    parts = []

    def rect(name, x, y, wx, wy):
        parts.append(
            modeler.create_rectangle(
                orientation="XY", origin=[x, y, z], sizes=[wx, wy], name=name
            ).name
        )

    rect("Patch1", -xc - Wp / 2, y_pb, Wp, Lp)
    rect("Patch2", xc - Wp / 2, y_pb, Wp, Lp)
    rect("Feed50", -Wf / 2, y_in, Wf, Lf50)
    rect("Transformer", -Wq / 2, y_q0, Wq, Lq)
    rect("Branch", -xc, y_j - Wb / 2, d, Wb)
    rect("Stub1", -xc - Wb / 2, y_j, Wb, S_STUB + 0.5 * scale)
    rect("Stub2", xc - Wb / 2, y_j, Wb, S_STUB + 0.5 * scale)

    top_name = modeler.unite(parts)
    top = modeler[top_name]
    top.name = "Top_Metal"

    # Port sheet.
    port_origin = [-Wf / 2, y_in, 0]
    port = modeler.create_rectangle(
        orientation="ZX", origin=port_origin, sizes=[h, Wf], name="Port1"
    )
    bb = port.bounding_box
    if abs((bb[3] - bb[0]) - Wf) > 1e-6 or abs((bb[5] - bb[2]) - h) > 1e-6:
        port.delete()
        port = modeler.create_rectangle(
            orientation="ZX", origin=port_origin, sizes=[Wf, h], name="Port1"
        )

    # Air region.
    region = modeler.create_region(
        pad_value=[pad] * 6,
        pad_type="Absolute Offset",
        name="Region",
    )

    hfss.assign_perfecte_to_sheets(["Ground", "Top_Metal"], name="PerfE1")
    hfss.assign_radiation_boundary_to_objects("Region", name="Rad1")
    hfss.lumped_port(
        assignment="Port1",
        integration_line=[[0, y_in, 0], [0, y_in, h]],
        impedance=Z_PORT,
        name="1",
        renormalize=True,
    )

    setup = hfss.create_setup("Setup1")
    setup.props["Frequency"] = f"{frequency_ghz}GHz"
    setup.props["MaximumPasses"] = 10
    setup.props["MinimumPasses"] = 2
    setup.props["MaxDeltaS"] = 0.02
    setup.props["BasisOrder"] = 1
    setup.update()
    setup.create_linear_step_sweep(
        unit="GHz",
        name="Sweep",
        start_frequency=f_start,
        stop_frequency=f_stop,
        step_size=0.05,
        sweep_type="Fast",
        save_fields=False,
    )

    hfss.save_project()

    result = {
        "status": "Patch array geometry created",
        "frequency_ghz": frequency_ghz,
        "geom_scale": round(float(geom_scale), 4),
        "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
        "setup": "Setup1",
        "sweep": "Sweep",
        "objects": ["Substrate", "Ground", "Top_Metal", "Port1", "Region"],
    }

    if solve:
        hfss.analyze()
        try:
            data = _pyaedt_extract_s11(hfss, "Setup1", "Sweep")
            result["simulation"] = {
                "solved": True,
                "s_parameters": data,
                "summary": hfss_sim.summarise_s_parameters(
                    data, frequency_hz=frequency_ghz * 1e9
                ),
                "resonance_hz": hfss_sim.resonant_frequency(data, "S11"),
            }
        except Exception as e:
            result["simulation"] = {"solved": True, "extract_error": str(e)}

    _keep_pyaedt(hfss)
    return result

def create_highpass_filter(frequency_ghz=2.4, solve=False, use_variables=True):
    from pyaedt import Hfss

    _patch_pyaedt_error_reporting()

    f0 = 2.4
    scale = f0 / frequency_ghz
    h = 1.6 * scale
    er = 4.4
    lam0 = 299.792458 / frequency_ghz
    lamg = lam0 / (er ** 0.5)
    w_line = 3.0 * scale
    gap = 1.0 * scale
    sec_len = (lamg / 8.0) * scale
    n_sec = 3
    sub_l = n_sec * sec_len + 2 * gap + 2 * 10 * scale
    sub_w = 40.0 * scale
    pad = lam0 / 4.0
    f_start = 0.5 * frequency_ghz
    f_stop = 2.0 * frequency_ghz
    f_solve = frequency_ghz
    Z_PORT = 50

    hfss = Hfss(
        project="HighpassFilter",
        design="Highpass",
        solution_type="Modal",
        non_graphical=False,
        new_desktop=True,
    )
    _reset_pyaedt_design(hfss)
    modeler = hfss.modeler
    modeler.model_units = "mm"

    substrate = modeler.create_box(
        origin=[-sub_w/2, -sub_l/2, 0],
        sizes=[sub_w, sub_l, h],
        name="Substrate",
        material="FR4_epoxy",
    )

    ground = modeler.create_rectangle(
        orientation="XY",
        origin=[-sub_w/2, -sub_l/2, 0],
        sizes=[sub_w, sub_l],
        name="Ground",
    )

    # Top conductor: 3 line sections separated by gaps.
    parts = []
    y = -sub_l/2 + 10 * scale
    for i in range(n_sec):
        r = modeler.create_rectangle(
            orientation="XY",
            origin=[-w_line/2, y, h],
            sizes=[w_line, sec_len],
            name=f"Sec{i+1}",
        )
        parts.append(r.name)
        y += sec_len + gap

    # Keep sections separate (gaps between them are the coupling capacitors).
    for pname in parts:
        hfss.assign_perfecte_to_sheets([pname], name="PerfE_" + pname)

    hfss.assign_perfecte_to_sheets(["Ground"], name="PerfE_Ground")

    # Port sheets at both ends.
    fw = w_line
    y_start = -sub_l/2 + 10 * scale
    y_end = y_start + (n_sec - 1) * (sec_len + gap) + sec_len
    port1 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_start, 0], sizes=[h, fw], name="Port1")
    bb = port1.bounding_box
    if abs((bb[3]-bb[0]) - fw) > 1e-6 or abs((bb[5]-bb[2]) - h) > 1e-6:
        port1.delete()
        port1 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_start, 0], sizes=[fw, h], name="Port1")

    port2 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_end - 0.1, 0], sizes=[h, fw], name="Port2")
    bb2 = port2.bounding_box
    if abs((bb2[3]-bb2[0]) - fw) > 1e-6 or abs((bb2[5]-bb2[2]) - h) > 1e-6:
        port2.delete()
        port2 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_end - 0.1, 0], sizes=[fw, h], name="Port2")

    region = modeler.create_region(pad_value=[pad]*6, pad_type="Absolute Offset", name="Region")
    hfss.assign_radiation_boundary_to_objects("Region", name="Rad1")

    hfss.lumped_port(assignment="Port1", integration_line=[[0, y_start, 0], [0, y_start, h]], impedance=Z_PORT, name="1", renormalize=True)
    hfss.lumped_port(assignment="Port2", integration_line=[[0, y_end - 0.1, 0], [0, y_end - 0.1, h]], impedance=Z_PORT, name="2", renormalize=True)

    setup = hfss.create_setup("Setup1")
    setup.props["Frequency"] = f"{frequency_ghz}GHz"
    setup.props["MaximumPasses"] = 10
    setup.props["MinimumPasses"] = 2
    setup.props["MaxDeltaS"] = 0.02
    setup.props["BasisOrder"] = 1
    setup.update()
    setup.create_linear_step_sweep(unit="GHz", name="Sweep", start_frequency=f_start, stop_frequency=f_stop, step_size=0.05, sweep_type="Fast", save_fields=False)

    hfss.save_project()

    result = {
        "status": "Highpass filter geometry created",
        "frequency_ghz": frequency_ghz,
        "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
        "setup": "Setup1",
        "sweep": "Sweep",
        "objects": ["Substrate", "Ground"] + parts + ["Port1", "Port2", "Region"],
    }
    if solve:
        hfss.analyze()
        try:
            data = _pyaedt_extract_s11(hfss, "Setup1", "Sweep", ports=2)
            result["simulation"] = {
                "solved": True,
                "s_parameters": data,
                "summary": hfss_sim.summarise_s_parameters(
                    data, frequency_hz=frequency_ghz * 1e9
                ),
                "resonance_hz": hfss_sim.resonant_frequency(data, "S11"),
            }
        except Exception as e:
            result["simulation"] = {"solved": True, "extract_error": str(e)}

    _keep_pyaedt(hfss)
    return result

def create_lowpass_filter(frequency_ghz=2.4, solve=False, use_variables=True):
    from pyaedt import Hfss

    _patch_pyaedt_error_reporting()

    f0 = 2.4
    scale = f0 / frequency_ghz
    h = 1.6 * scale
    er = 4.4
    lam0 = 299.792458 / frequency_ghz
    lamg = lam0 / (er ** 0.5)
    w_high = 1.0 * scale
    w_low = 5.0 * scale
    sec_len = (lamg / 8.0) * scale
    n_sec = 5
    widths = [w_low, w_high, w_low, w_high, w_low]
    sub_l = n_sec * sec_len + 2.0
    sub_w = 40.0 * scale
    pad = lam0 / 4.0
    f_start = 0.5 * frequency_ghz
    f_stop = 2.0 * frequency_ghz
    f_solve = frequency_ghz
    Z_PORT = 50

    hfss = Hfss(
        project="LowpassFilter",
        design="Lowpass",
        solution_type="Modal",
        non_graphical=False,
        new_desktop=True,
    )
    _reset_pyaedt_design(hfss)
    modeler = hfss.modeler
    modeler.model_units = "mm"

    substrate = modeler.create_box(
        origin=[-sub_w/2, -sub_l/2, 0],
        sizes=[sub_w, sub_l, h],
        name="Substrate",
        material="FR4_epoxy",
    )

    ground = modeler.create_rectangle(
        orientation="XY",
        origin=[-sub_w/2, -sub_l/2, 0],
        sizes=[sub_w, sub_l],
        name="Ground",
    )

    # Stepped impedance sections along Y, starting at board edge.
    parts = []
    y = -sub_l/2
    for i in range(n_sec):
        w = widths[i]
        r = modeler.create_rectangle(
            orientation="XY",
            origin=[-w/2, y, h],
            sizes=[w, sec_len],
            name=f"Sec{i+1}",
        )
        parts.append(r.name)
        y += sec_len

    top_name = modeler.unite(parts)
    top = modeler[top_name]
    top.name = "Top_Metal"

    hfss.assign_perfecte_to_sheets(["Ground", "Top_Metal"], name="PerfE1")

    # Port sheets at both ends (vertical, microstrip port).
    fw = 3.0 * scale
    # Port 1 at y = -sub_l/2
    port1 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, -sub_l/2, 0], sizes=[h, fw], name="Port1")
    bb = port1.bounding_box
    if abs((bb[3]-bb[0]) - fw) > 1e-6 or abs((bb[5]-bb[2]) - h) > 1e-6:
        port1.delete()
        port1 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, -sub_l/2, 0], sizes=[fw, h], name="Port1")

    # Port 2 at y = sub_l/2 - sec_len (end of last section, approx)
    y_end = -sub_l/2 + n_sec * sec_len
    port2 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_end - 0.1, 0], sizes=[h, fw], name="Port2")
    bb2 = port2.bounding_box
    if abs((bb2[3]-bb2[0]) - fw) > 1e-6 or abs((bb2[5]-bb2[2]) - h) > 1e-6:
        port2.delete()
        port2 = modeler.create_rectangle(orientation="ZX", origin=[-fw/2, y_end - 0.1, 0], sizes=[fw, h], name="Port2")

    region = modeler.create_region(pad_value=[pad]*6, pad_type="Absolute Offset", name="Region")
    hfss.assign_radiation_boundary_to_objects("Region", name="Rad1")

    hfss.lumped_port(assignment="Port1", integration_line=[[0, -sub_l/2, 0], [0, -sub_l/2, h]], impedance=Z_PORT, name="1", renormalize=True)
    hfss.lumped_port(assignment="Port2", integration_line=[[0, y_end - 0.1, 0], [0, y_end - 0.1, h]], impedance=Z_PORT, name="2", renormalize=True)

    setup = hfss.create_setup("Setup1")
    setup.props["Frequency"] = f"{frequency_ghz}GHz"
    setup.props["MaximumPasses"] = 10
    setup.props["MinimumPasses"] = 2
    setup.props["MaxDeltaS"] = 0.02
    setup.props["BasisOrder"] = 1
    setup.update()
    setup.create_linear_step_sweep(unit="GHz", name="Sweep", start_frequency=f_start, stop_frequency=f_stop, step_size=0.05, sweep_type="Fast", save_fields=False)

    hfss.save_project()

    result = {
        "status": "Lowpass filter geometry created",
        "frequency_ghz": frequency_ghz,
        "port": {"name": "1", "type": "lumped", "impedance": Z_PORT},
        "setup": "Setup1",
        "sweep": "Sweep",
        "objects": ["Substrate", "Ground", "Top_Metal", "Port1", "Port2", "Region"],
    }
    if solve:
        hfss.analyze()
        try:
            data = _pyaedt_extract_s11(hfss, "Setup1", "Sweep", ports=2)
            result["simulation"] = {
                "solved": True,
                "s_parameters": data,
                "summary": hfss_sim.summarise_s_parameters(
                    data, frequency_hz=frequency_ghz * 1e9
                ),
                "resonance_hz": hfss_sim.resonant_frequency(data, "S11"),
            }
        except Exception as e:
            result["simulation"] = {"solved": True, "extract_error": str(e)}

    _keep_pyaedt(hfss)
    return result
