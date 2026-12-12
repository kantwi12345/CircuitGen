from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import os

from backend.claude_client import ask_claude
from tools.antenna_library import SUBSTRATES
from tools.antenna_calcs import patch_dimensions, patch_layout
from tools.design_params import (
    make_design_params,
    save_design,
    load_design,
    list_designs,
    build_from_params,
)
from tools.hfss_com import (
    create_project,
    create_patch_antenna,
    create_monopole_antenna,
    create_dipole_antenna,
    create_yagi_uda_antenna_prototype,
    create_bsfa_band_stop_filter,
    create_slot_antenna,
    create_loop_antenna,
    create_horn_antenna,
    create_lpda_antenna,
    create_helix_antenna,
    create_vivaldi_antenna,
    create_patch_array_antenna,
    create_lowpass_filter,
    create_highpass_filter,
    simulate_antenna,
)
from tools.dual_band_cp import create_dual_band_cp_antenna
app = FastAPI()

static_dir = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "static",
)
app.mount("/ui", StaticFiles(directory=static_dir, html=True), name="ui")


from pydantic import BaseModel

class YagiPrototypeRequest(BaseModel):
    frequency_ghz: float = 2.5

class DipoleRequest(BaseModel):
    frequency_ghz: float = 2.4

class MonopoleRequest(BaseModel):
    frequency_ghz: float = 2.4

class DesignRequest(BaseModel):
    prompt: str


class AntennaRequest(BaseModel):
    antenna_type: str
    frequency_ghz: float = 2.4
    substrate: str = "FR4"
    thickness_mm: float = 1.6
    design: str = None          # optional: name of a saved design set


class AntennaSimulateRequest(BaseModel):
    antenna_type: str = "monopole"
    frequency_ghz: float = 2.4
    substrate: str = "FR4"
    thickness_mm: float = 1.6
    span_ghz: float = 0.5
    sweep_count: int = 101
    port_count: int = 1
    solve: bool = True
    results_dir: str = None
    project_path: str = None
    optimize: bool = True
    target_s11_db: float = -18.0
    include_traces: bool = False   # keep the S11 sweep trace for plotting


class DesignParamsRequest(BaseModel):
    name: str
    antenna_type: str = "patch"
    frequency_ghz: float = 2.4
    substrate: str = "FR4"
    thickness_mm: float = None
    feed_type: str = "edge_inset"
    patch_width_mm: float = None
    patch_length_mm: float = None
    radiator_radius_mm: float = None
    save: bool = True


class BuildFromDesignRequest(BaseModel):
    name: str


@app.get("/")
def root():
    return {
        "message": "CircuitGen API is running"
    }


@app.get("/health")
def health():
    return {
        "status": "ok"
    }


@app.get("/tools")
def tools():
    return {
        "tools": [
            "hfss",
        ]
    }


@app.post("/design")
def design(req: DesignRequest):

    result = ask_claude(req.prompt)

    return {
        "response": result
    }


@app.get("/hfss/new_project")
def hfss_new_project():
    return create_project()


@app.get("/hfss/create_design")
def hfss_create_design():
    return create_project()


@app.post("/hfss/create_antenna")
def create_antenna(req: AntennaRequest):

    substrate = SUBSTRATES[req.substrate]

    if req.antenna_type.lower() == "patch":

        layout = patch_layout(
            req.frequency_ghz,
            er=substrate["er"],
            h_mm=req.thickness_mm,
        )

        return {
            "antenna": "patch",
            "substrate": req.substrate,
            "frequency_ghz": req.frequency_ghz,
            "dimensions": layout,
            "geometry_checks": layout["checks"] or ["all geometric checks passed"],
        }

    return {
        "error": "antenna type not implemented"
    }


@app.post("/hfss/build_patch")
def build_patch(req: AntennaRequest):

    substrate = SUBSTRATES[req.substrate]

    return create_patch_antenna(
        frequency_ghz=req.frequency_ghz,
        thickness_mm=req.thickness_mm,
        er=substrate["er"],
        substrate=req.substrate,
    )

@app.post("/hfss/build_monopole")
def build_monopole(request: MonopoleRequest):

    result = create_monopole_antenna(
        frequency_ghz=request.frequency_ghz
    )

    return result

@app.post("/hfss/build_dipole")
def build_dipole(request: DipoleRequest):

    return create_dipole_antenna(
        frequency_ghz=request.frequency_ghz
    )

@app.post("/hfss/build_yagi_prototype")
def build_yagi_prototype(
    request: YagiPrototypeRequest
):

    return create_yagi_uda_antenna_prototype(
        frequency_ghz=request.frequency_ghz
    )


@app.post("/hfss/build")
def build_antenna(req: AntennaRequest):

    antenna_type = req.antenna_type.lower()

    # dual-band 2.45/5.8 GHz CP slot antenna - fixed paper geometry,
    # built by running the user's AEDT script in the live desktop
    if antenna_type in ("dual_band_cp", "dualband", "cp_slot"):
        try:
            return create_dual_band_cp_antenna(
                frequency_ghz=req.frequency_ghz,
                solve=False,
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    # these prototypes have no parametric layout, build them directly
    if antenna_type in ("yagi", "yagi_uda"):
        try:
            return create_yagi_uda_antenna_prototype(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("bsfa", "band_stop", "bandstop"):
        try:
            return create_bsfa_band_stop_filter(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("slot",):
        try:
            return create_slot_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("loop",):
        try:
            return create_loop_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("horn",):
        try:
            return create_horn_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("lpda",):
        try:
            return create_lpda_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("helix", "helical"):
        try:
            return create_helix_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("vivaldi",):
        try:
            return create_vivaldi_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("patch_array", "patcharray"):
        try:
            return create_patch_array_antenna(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("lowpass", "low_pass"):
        try:
            return create_lowpass_filter(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    if antenna_type in ("highpass", "high_pass"):
        try:
            return create_highpass_filter(
                frequency_ghz=req.frequency_ghz
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }

    # build from a saved design parameter set when one is named
    if req.design:
        try:
            params = load_design(req.design)
        except FileNotFoundError as exc:
            return {"error": str(exc)}

        try:
            return build_from_params(params)
        except ValueError as exc:
            return {"error": str(exc)}

    # otherwise derive a parameter set from the request and build from it
    try:
        params = make_design_params(
            name=f"{antenna_type}_{req.frequency_ghz}GHz",
            antenna_type=antenna_type,
            frequency_ghz=req.frequency_ghz,
            substrate=req.substrate,
            thickness_mm=req.thickness_mm,
        )
    except ValueError as exc:
        return {"error": str(exc)}

    try:
        result = build_from_params(params)
    except ValueError as exc:
        return {"error": str(exc)}

    result["design_parameters"] = params
    return result


@app.post("/hfss/simulate")
def simulate(req: AntennaSimulateRequest):
    """Build an antenna, solve it in HFSS and return the S parameters."""

    antenna_type = req.antenna_type.lower()

    # dual-band 2.45/5.8 GHz CP slot: build + full solve (~45-50 min:
    # 10 adaptive passes + 226-point Discrete sweep), then collect the
    # S11/AR reports into the response.
    if antenna_type in ("dual_band_cp", "dualband", "cp_slot"):
        try:
            result = create_dual_band_cp_antenna(
                frequency_ghz=req.frequency_ghz,
                solve=True,
            )
        except Exception as exc:      # noqa: BLE001 - HFSS COM errors
            return {
                "error": str(exc),
                "antenna_type": antenna_type,
                "frequency_ghz": req.frequency_ghz,
            }
        simulation = result.get("simulation") or {}
        if not req.include_traces:
            simulation.pop("s_parameters", None)
        return result

    build_kwargs = {}

    if antenna_type == "patch":
        substrate = SUBSTRATES.get(req.substrate)
        if substrate is None:
            return {"error": f"unknown substrate: {req.substrate}"}
        build_kwargs = {
            "thickness_mm": req.thickness_mm,
            "er": substrate["er"],
            "substrate": req.substrate,
        }

    try:
        result = simulate_antenna(
            antenna_type=antenna_type,
            frequency_ghz=req.frequency_ghz,
            results_dir=req.results_dir,
            project_path=req.project_path,
            port_count=req.port_count,
            span_ghz=req.span_ghz,
            sweep_count=req.sweep_count,
            solve=req.solve,
            optimize=req.optimize,
            target_s11_db=req.target_s11_db,
            **build_kwargs,
        )
    except Exception as exc:      # noqa: BLE001 - report the failure cleanly
        return {
            "error": str(exc),
            "antenna_type": antenna_type,
            "frequency_ghz": req.frequency_ghz,
        }

    simulation = result.get("simulation") or {}
    result["simulation"] = simulation

    # the raw traces are large; keep a trimmed S11 trace only when the
    # caller (the web UI) explicitly asks for plotting data
    if req.include_traces:
        simulation["s_parameters"] = _trim_s11_trace(
            simulation.get("s_parameters")
        )
    else:
        simulation.pop("s_parameters", None)

    return result


def _trim_s11_trace(s_parameters):
    """Reduce extracted S parameters to plottable {freq, dB} arrays."""

    trimmed = {}

    for label, data in (s_parameters or {}).items():
        traces = data.get("traces") or {}
        db_key = next((k for k in traces if k.startswith("dB(")), None)
        if db_key is None:
            continue
        values = traces.get(db_key) or []
        frequencies = data.get("frequencies_hz") or []
        if not values or not frequencies:
            continue
        trimmed[label] = {
            "frequencies_hz": frequencies,
            "db": values,
        }

    return trimmed


# --------------------------------------------------------------------------
# Saved run artifacts under results/ - powers the UI history panel
# --------------------------------------------------------------------------

results_root = os.path.join(os.path.dirname(static_dir), "results")


@app.get("/hfss/results")
def list_result_files():
    """List every saved result JSON under results/, newest first."""

    entries = []

    if os.path.isdir(results_root):
        for dirpath, _dirs, files in os.walk(results_root):
            for name in files:
                if not name.lower().endswith(".json"):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, results_root).replace(os.sep, "/")
                stat = os.stat(full)
                entries.append({
                    "path": rel,
                    "name": name,
                    "group": os.path.relpath(dirpath, results_root)
                    .replace(os.sep, "/"),
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                })

    entries.sort(key=lambda e: e["modified"], reverse=True)
    return {"results": entries}


@app.get("/hfss/results/{relpath:path}")
def get_result_file(relpath: str):
    """Serve one saved result JSON, refusing paths outside results/."""

    full = os.path.realpath(os.path.join(results_root, relpath))
    root = os.path.realpath(results_root)

    if not full.startswith(root + os.sep) or not full.lower().endswith(".json"):
        return {"error": "result not found"}

    if not os.path.isfile(full):
        return {"error": "result not found"}

    return FileResponse(full, media_type="application/json")


# --------------------------------------------------------------------------
# Design parameters - set the design before anything is built
# --------------------------------------------------------------------------

@app.post("/design/params")
def create_design_params(req: DesignParamsRequest):

    try:
        params = make_design_params(
            name=req.name,
            antenna_type=req.antenna_type,
            frequency_ghz=req.frequency_ghz,
            substrate=req.substrate,
            thickness_mm=req.thickness_mm,
            feed_type=req.feed_type,
            patch_width_mm=req.patch_width_mm,
            patch_length_mm=req.patch_length_mm,
            radiator_radius_mm=req.radiator_radius_mm,
        )
    except ValueError as exc:
        return {"error": str(exc)}

    saved = None
    if req.save:
        saved = save_design(params)

    return {
        "status": "design parameters ready",
        "saved_to": saved,
        "parameters": params,
    }


@app.get("/design/params")
def get_design_params():
    return {
        "designs": list_designs(),
    }


@app.get("/design/params/{name}")
def get_design_param(name: str):
    try:
        return load_design(name)
    except FileNotFoundError as exc:
        return {"error": str(exc)}


@app.post("/design/build")
def build_from_design(req: BuildFromDesignRequest):

    try:
        params = load_design(req.name)
    except FileNotFoundError as exc:
        return {"error": str(exc)}

    try:
        result = build_from_params(params)
    except ValueError as exc:
        return {"error": str(exc)}

    return {
        "design": params["name"],
        "result": result,
    }
