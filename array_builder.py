"""Parametrized rebuild of the Array_2by2_28GHz HFSS design.

The design shipped with hard-coded geometry (design variables exist but
nothing references them), so optimization requires rebuilding the design
from a parameter dict.  ``build_array`` reproduces the original geometry
exactly for DEFAULT_PARAMS (verified against the user's build script
phased_array_2x2_complete_hfss.py) and supports these knobs:

    Wp, Lp   patch width / length (mm)          - resonance + BW
    Wfeed    feed line width (mm)               - match
    Wt, Lt   transformer width / length (mm)     - match depth
    px, py   element pitch in x / y (mm)         - scan / grating lobes
    f_start, f_stop, f_step  frequency sweep     - solve cost / BW metric

Derived quantities (keep ports anchored at the substrate edge x=y=-5):
    LfeedA = 5 - Wp/2 - Lt     horizontal feed length (ports 1, 2)
    LfeedB = 5 - Lp/2 - Lt     vertical feed length   (ports 3, 4)
    ARRAY_L = max(px+Wp/2, py+Lp/2) + 7.663   substrate/ground size

Electrical port map (unchanged from the original file):
    port 1 -> patch3 (0, py)      left edge, x-polarized
    port 2 -> patch1 (0, 0)       left edge, x-polarized
    port 3 -> patch1 (0, 0)       bottom edge, y-polarized
    port 4 -> patch4 (px, 0)      bottom edge, y-polarized
    patch2 (px, py) has no port; all four patches are galvanically
    bridged by Perfect-E sheets (Rectangle5/5_1 at z=h, 6/7 at ztop).
"""

try:
    from ansys.aedt.core import Hfss  # noqa: F401
except ImportError:
    from pyaedt import Hfss  # noqa: F401

# ---------------------------------------------------------------- defaults
DEFAULT_PARAMS = {
    "Wp": 3.47,               # patch width  (x)
    "Lp": 3.47,               # patch length (y)
    "Wfeed": 0.72,            # feed line width
    "Wt": 0.05,               # transformer width
    "Lt": 1.0,                # transformer length
    "px": 7.092,              # element pitch x
    "py": 6.727,              # element pitch y
    "h": 0.25,                # substrate thickness
    "tCu": 0.0175,            # copper thickness
    "PAD": 3.57142857142857,  # radiation-region padding
    "f_start": 26.5,          # sweep start (GHz)
    "f_stop": 29.5,           # sweep stop  (GHz)
    "f_step": 0.05,           # sweep step  (GHz)
}

# Small hand-tweaked offsets from the original file (mm, relative to the
# target patch center).  Preserved so the default rebuild is identical.
_DY_FEED_P1 = -0.007   # port 1 feed line y-center   (6.72 vs py 6.727)
_DY_TRAN_P1 = -0.052   # port 1 transformer y-center (6.675)
_DX_FEED_P4 = 0.268    # port 4 feed line x-center   (7.36 vs px 7.092)
_DX_TRAN_P4 = 0.258    # port 4 transformer x-center (7.35)
_DX_TRAN_P3 = 0.05     # port 3 transformer x-center (0.05 vs 0)
_BRIDGE_MARG = 2.663   # substrate margin past outer patch edge

SUB_MAT = "Rogers RT/duroid 5880 (tm)"
ARRAY_DESIGN = "Array_2by2_28GHz"
FALLBACK_DESIGN = "HFSSDesign1"


def ensure_substrate_material(app):
    global SUB_MAT
    if not app.materials.exists_material(SUB_MAT):
        mat = app.materials.add_material("RT_duroid_5880")
        mat.permittivity = 2.2
        mat.dielectric_loss_tangent = 0.0009
        SUB_MAT = "RT_duroid_5880"


def insert_sphere(app, name, theta, phi):
    """Design-level infinite sphere (AEDT 2022.1 HFSS design API).

    ``theta``/``phi`` are (start, stop, step) in degrees; definition
    "Theta-Phi" maps x -> theta and y -> phi angles.
    """
    return app.insert_infinite_sphere(
        definition="Theta-Phi",
        x_start=theta[0], x_stop=theta[1], x_step=theta[2],
        y_start=phi[0], y_stop=phi[1], y_step=phi[2],
        units="deg", name=name)


def copper_box(m, name, x, y, z, sx, sy, sz):
    b = m.create_box(origin=[x, y, z], sizes=[sx, sy, sz],
                     name=name, material="copper")
    b.color = (184, 115, 51)
    return b


def vertical_sheet(m, name, orientation, origin, span, height, width_axis):
    """Vertical sheet; sizes order differs between PyAEDT releases, so the
    bounding box is checked and the sheet rebuilt with swapped sizes."""
    sheet = m.create_rectangle(orientation=orientation, origin=origin,
                               sizes=[span, height], name=name)
    bb = sheet.bounding_box
    w = bb[3 + width_axis] - bb[width_axis]
    z = bb[5] - bb[2]
    if abs(w - span) > 1e-6 or abs(z - height) > 1e-6:
        sheet.delete()
        sheet = m.create_rectangle(orientation=orientation, origin=origin,
                                   sizes=[height, span], name=name)
    return sheet


def build_array(hfss, params=None, design_name=ARRAY_DESIGN, wipe=True):
    """Build geometry for a design from a parameter dict.

    ``design_name`` defaults to the user's design name; optimization
    passes a fresh per-iteration name plus ``wipe=False`` (the design is
    created by the attach step) so the delete+insert AEDT-2022.1 code path
    is not exercised repeatedly.
    """
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update(params)

    Wp, Lp = p["Wp"], p["Lp"]
    Wfeed, Wt, Lt = p["Wfeed"], p["Wt"], p["Lt"]
    px, py = p["px"], p["py"]
    h, tCu, PAD = p["h"], p["tCu"], p["PAD"]
    ztop = h + tCu

    LfeedA = 5.0 - Wp / 2.0 - Lt          # horizontal feeds (ports 1,2)
    LfeedB = 5.0 - Lp / 2.0 - Lt          # vertical feeds   (ports 3,4)
    if LfeedA <= 0.1 or LfeedB <= 0.1:
        raise ValueError(f"Lt={Lt} too large for patch Wp={Wp}/Lp={Lp}: "
                         f"feed lengths {LfeedA:.3f}/{LfeedB:.3f}")
    ARRAY_L = max(px + Wp / 2.0, py + Lp / 2.0) + _BRIDGE_MARG + 5.0

    # Electrical port positions
    yc1 = py + _DY_FEED_P1          # port 1 feed y-center
    yc1t = py + _DY_TRAN_P1         # port 1 transformer y-center
    xc4 = px + _DX_FEED_P4          # port 4 feed x-center
    xc4t = px + _DX_TRAN_P4         # port 4 transformer x-center
    xc3t = _DX_TRAN_P3              # port 3 transformer x-center

    # -------------------------------------------------- design lifecycle
    if wipe:
        if design_name in hfss.design_list:
            hfss.delete_design(design_name, fallback_design=FALLBACK_DESIGN)
        hfss.insert_design(design_name, solution_type="Modal")
    hfss.set_active_design(design_name)

    m = hfss.modeler
    m.model_units = "mm"
    ensure_substrate_material(hfss)

    # Design variables (reference only - geometry is computed in Python)
    hfss["f"] = "28GHz"
    hfss["Er"] = "2.2"
    hfss["h"] = f"{h}mm"
    hfss["tanD"] = "0.001"
    hfss["Wp"] = f"{Wp}mm"
    hfss["Lp"] = f"{Lp}mm"
    hfss["Wfeed"] = f"{Wfeed}mm"
    hfss["Wt"] = f"{Wt}mm"
    hfss["Lt"] = f"{Lt}mm"
    hfss["tCu"] = f"{tCu}mm"
    hfss["Lfeed"] = f"{LfeedA}mm"

    # ---------------------------------------------------------- stackup
    substrate = m.create_box(origin=[-5, -5, 0],
                             sizes=[ARRAY_L, ARRAY_L, h],
                             name="Substrate", material=SUB_MAT)
    substrate.color = (143, 175, 143)
    copper_box(m, "Ground", -5, -5, -tCu, ARRAY_L, ARRAY_L, tCu)

    # ---------------------------------------------------------- patches
    for name, cx, cy in (("patch", 0.0, 0.0),
                         ("patch4", px, 0.0),
                         ("patch3", 0.0, py),
                         ("patch2", px, py)):
        copper_box(m, name, cx - Wp / 2.0, cy - Lp / 2.0, h,
                   Wp, Lp, tCu)

    # --------------------------------------- feeds and transformers
    # (name, origin x, origin y, size x, size y)
    feeds = [
        # port 2: left edge of patch1, horizontal
        ("port1_feed", -5.0, -Wfeed / 2.0, LfeedA, Wfeed),
        ("p1_transformer", -5.0 + LfeedA, -Wt / 2.0, Lt, Wt),
        # port 3: bottom edge of patch1, vertical
        ("port2_feed", -Wfeed / 2.0, -5.0, Wfeed, LfeedB),
        ("p2_tranformer", xc3t - Wt / 2.0, -5.0 + LfeedB, Wt, Lt),
        # port 4: bottom edge of patch4, vertical
        ("port3_feed", xc4 - Wfeed / 2.0, -5.0, Wfeed, LfeedB),
        ("p3_tranformer", xc4t - Wt / 2.0, -5.0 + LfeedB, Wt, Lt),
        # port 1: left edge of patch3, horizontal
        ("port4_feed", -5.0, yc1 - Wfeed / 2.0, LfeedA, Wfeed),
        ("p4_transformer", -5.0 + LfeedA, yc1t - Wt / 2.0, Lt, Wt),
    ]
    for name, x, y, sx, sy in feeds:
        copper_box(m, name, x, y, h, sx, sy, tCu)

    # --------------------------------- Perfect-E links between patches
    m.create_rectangle("XY", [-0.2, Lp / 2.0, h], [0.6, py - Lp],
                       name="Rectangle5")
    m.create_rectangle("XY", [px - 0.292, Lp / 2.0, h], [0.6, py - Lp],
                       name="Rectangle5_1")
    m.create_rectangle("XY", [Wp / 2.0, py - 0.277, ztop], [px - Wp, 0.6],
                       name="Rectangle6")
    m.create_rectangle("XY", [Wp / 2.0, -0.25, ztop], [px - Wp, 0.5],
                       name="Rectangle7")
    hfss.assign_perfecte_to_sheets(["Rectangle5"], name="PerfE1")
    hfss.assign_perfecte_to_sheets(["Rectangle7"], name="PerfE2")
    hfss.assign_perfecte_to_sheets(["Rectangle5_1"], name="PerfE3")
    hfss.assign_perfecte_to_sheets(["Rectangle6"], name="PerfE4")

    # ------------------------------------------------------ port sheets
    vertical_sheet(m, "Rectangle3", "YZ",
                   [-5.0, yc1 - Wfeed / 2.0, 0.0], Wfeed, h, 1)
    vertical_sheet(m, "Rectangle4", "YZ",
                   [-5.0, -Wfeed / 2.0, 0.0], Wfeed, h, 1)
    vertical_sheet(m, "Rectangle2", "ZX",
                   [-Wfeed / 2.0, -5.0, 0.0], Wfeed, h, 0)
    vertical_sheet(m, "Rectangle1", "ZX",
                   [xc4 - Wfeed / 2.0, -5.0, 0.0], Wfeed, h, 0)

    ports = [
        ("1", "Rectangle3", [[-5.0, yc1, 0.0], [-5.0, yc1, h]]),
        ("2", "Rectangle4", [[-5.0, 0.0, 0.0], [-5.0, 0.0, h]]),
        ("3", "Rectangle2", [[0.0, -5.0, 0.0], [0.0, -5.0, h]]),
        ("4", "Rectangle1", [[xc4, -5.0, 0.0], [xc4, -5.0, h]]),
    ]
    for pname, sheet, line in ports:
        hfss.lumped_port(assignment=sheet, integration_line=line,
                         impedance=50, name=pname, renormalize=True)

    # --------------------------------------------------- region + setup
    m.create_region(pad_value=[PAD] * 6, pad_type="Absolute Offset",
                    name="RadiatingSurface")
    hfss.assign_radiation_boundary_to_objects("RadiatingSurface",
                                              name="Open1")

    _add_auto_setup(hfss, "Setup1", save_fields=True,
                    f_start=p["f_start"], f_stop=p["f_stop"],
                    f_step=p["f_step"])

    # ---------------------------------------------------------- spheres
    insert_sphere(hfss, "3D", (0, 180, 2), (-180, 180, 2))
    insert_sphere(hfss, "Elevation", (-180, 180, 1), (0, 90, 90))
    insert_sphere(hfss, "Azimuth", (90, 90, 0), (-180, 180, 1))

    p["_derived"] = {"LfeedA": round(LfeedA, 4), "LfeedB": round(LfeedB, 4),
                     "ARRAY_L": round(ARRAY_L, 4)}
    return p


def _add_auto_setup(app, name, save_fields, f_start, f_stop, f_step):
    """HfssDrivenAuto setup with a LinearStep sweep (original recipe)."""
    try:
        setup = app.create_setup(name, setup_type="HFSSDrivenAuto")
        setup.props["AutoSolverSetting"] = "Balanced"
        setup.props["Sweeps"] = {
            "Sweep": {
                "RangeType": "LinearStep",
                "RangeStart": f"{f_start}GHz",
                "RangeEnd": f"{f_stop}GHz",
                "RangeStep": f"{f_step}GHz",
            }
        }
        setup.props["SaveAnyFields"] = save_fields
        setup.props["SaveRadFieldsOnly"] = False
        setup.update()
    except Exception as exc:  # noqa: BLE001 - fall back to classic setup
        print(f"Auto setup not available ({exc}); using classic driven "
              f"setup.")
        setup = app.create_setup(name)
        setup.props["Frequency"] = "28GHz"
        setup.props["MaximumPasses"] = 10
        setup.props["MinimumPasses"] = 2
        setup.props["MaxDeltaS"] = 0.02
        setup.props["BasisOrder"] = 1
        setup.update()
        setup.create_linear_step_sweep(
            unit="GHz", start_frequency=f_start, stop_frequency=f_stop,
            step_size=f_step, name="Sweep", sweep_type="Interpolating",
            save_fields=save_fields)
    return setup
