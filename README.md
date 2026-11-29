# CircuitGen

CircuitGen is a programmable HFSS automation platform that generates
antenna and filter geometries in Ansys Electronics Desktop (HFSS), driven
through a FastAPI backend and a web UI. It uses PyWin32 COM automation for
most antenna types and PyAEDT for the more complex geometries.

## Features

### HFSS automation
- Automatic HFSS project and design creation
- Automatic geometry generation for 13 antenna/filter types
- Radiation boundary + perfect-E boundaries
- Geometry-only build path (excitation, analysis setup and frequency
  sweep are configured automatically)
- Design parameters: set frequency/substrate/thickness, then derive geometry
- Design variables written into HFSS's Local Variables table
- All dimensions scale with wavelength (valid at any frequency)

### FastAPI interface
- `/hfss/build` — build an antenna/filter
- `/hfss/simulate` — build, solve and extract S-parameters
- `/health`, `/tools` — discovery
- Web UI at `http://127.0.0.1:8000/ui/`

### CLI + Web UI
- Web UI at `http://127.0.0.1:8000/ui/` — select type, set frequency, build

## Supported antennas

1. **Patch** — microstrip patch (FR4/Rogers), parametric feed
2. **Monopole** — quarter-wave monopole
3. **Dipole** — half-wave dipole with feed gap
4. **Yagi-Uda** — 4-element Yagi (reflector + driven + 3 directors)
5. **BSFA** — band-stop filter for RF chokes (disc monopole on FR4 with notch stubs)
6. **Slot** — microstrip-fed rectangular slot
7. **Loop** — circular loop (torus) with feed gap
8. **Horn** — pyramidal horn (X-band preset, scalable)
9. **LPDA** — log-periodic dipole array (10 elements)
10. **Helix** — axial-mode helical antenna (PyAEDT)
11. **Vivaldi** — antipodal Vivaldi (PyAEDT)
12. **Patch Array** — 2×1 microstrip patch array (PyAEDT)

## Technology stack

### Backend
- Python 3.9+
- FastAPI, Uvicorn, Pydantic
- PyWin32 (COM automation)
- PyAEDT / Ansys AEDT (complex geometries)

### Requirements
- Windows (COM automation is Windows-only)
- Ansys HFSS / Electronics Desktop installed (tested on 2022 R1, v221)
- .NET runtime (required by PyAEDT)

## Setup

```bash
git clone https://github.com/kantwi12345/CircuitGen.git
cd CircuitGen
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Running

```bash
venv\Scripts\python.exe -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000/ui/`.

Do **not** use `--reload` (causes stale bytecode issues). If the port is busy, kill existing uvicorn/python processes first.

## Environment

The repo ships a `.env` file. Fill in any API keys there if using Claude integration.

## Notes

- The `Ansoft/` folder contains reference HFSS scripts and saved designs (optional, for manual use).
- `results/` is generated at runtime.
- PyAEDT-based antennas (Helix, Vivaldi, Patch Array, BSFA) launch their own HFSS instance and are meant to be solved manually in HFSS.
- COM-based antennas (Patch, Monopole, Dipole, Yagi, Slot, Loop, Horn, LPDA) build in the existing HFSS instance.
