"""Shared extraction + scoring for the Array_2by2_28GHz optimization.

Proven recipes (AEDT 2022.1 / pyaedt 0.17.5, verified by probes):

* Far field: raw ``GetSolutionDataPerVariation`` with exactly ONE
  expression per call (multi-expression calls raise E_INVALIDARG) and
  context ``["Context:=", "3D"]``.  ``Setup1 : LastAdaptive`` holds the
  saved 3D-sphere data (SaveAnyFields=true).
* Sphere grid: Theta is the per-point inner loop in RADIANS; Phi comes
  back as the 181 unique values, so ``phi[i] = ph_unique[i // 91]``.
  Both dB and complex (rE*) expressions are aligned on the same grid.
* Efficiency: no ``RadiationEffTotal`` quantity exists on this AEDT -
  derive it as ``10^((dB(GainTotal) - dB(DirTotal)) / 10)`` (constant
  over the sphere).  RealizedGain additionally carries the mismatch
  loss, so use Gain (not RealizedGain) for radiation efficiency.
* EditSources changes the far-field report (verified): per-source
  complex ``rETheta``/``rEPhi`` patterns combine linearly, giving exact
  scan/taper patterns (phase steering, amplitude taper, scan loss,
  pointing error, SLL, grating lobes) from ONE solve.
"""

import math

try:
    from ansys.aedt.core import Hfss
except ImportError:
    from pyaedt import Hfss

PROJECT = r"C:\Users\Hulede\Documents\Ansoft\Phased_Array_2x2.aedt"
DESIGN = "Array_2by2_28GHz"
SETUP = "Setup1"
SOLUTION = "Setup1 : Sweep"
F0_HZ = 28e9
C_MM_S = 2.99792458e11          # speed of light in mm/s
LAMBDA_MM = C_MM_S / F0_HZ      # 10.707 mm at 28 GHz
K_RAD_MM = 2.0 * math.pi / LAMBDA_MM
SLL_CONE_DEG = 20.0             # exclusion cone around the main beam

# User targets: metric -> (op, value); op in {"<=", ">=", "max"}
TARGETS = {
    "s11_at_28_db": ("<=", -15.0),
    "bw10_pct": (">=", 5.0),
    "radiation_eff_pct": (">=", 80.0),
    "peak_realized_gain_db": ("max", None),
    "sll_3d_db": ("<=", -15.0),
    "isolation_at_28_db": (">=", 15.0),
    "pointing_err_deg": ("<=", 2.0),
    "scan_loss_db": ("<=", 3.0),
    "scan_pointing_err_deg": ("<=", 2.0),
}


# ----------------------------------------------------------------- attach
def attach(project=PROJECT, design=DESIGN):
    """Attach to the running AEDT desktop that already holds the project."""
    try:
        hfss = Hfss(project=project, non_graphical=False, new_desktop=False)
    except Exception as exc:  # noqa: BLE001 - stale lock after a crash
        import os
        if "locked" in str(exc).lower() and os.path.exists(project + ".lock"):
            os.remove(project + ".lock")
            hfss = Hfss(project=project, non_graphical=False,
                        new_desktop=False)
        else:
            raise
    hfss.set_active_design(design)
    return hfss


# ------------------------------------------------------------- edit sources
def set_sources(hfss, weights=None):
    """Set per-source (magnitude, phase).  ``None`` = all ports 1W / 0deg.

    Keys are the raw excitation names with the mode suffix (``"1:1"``).
    """
    modes = [s + ":1" for s in hfss.osolution.GetAllSources()]
    if weights is None:
        weights = {m: ("1W", "0deg") for m in modes}
    ctxt = [["IncludePortPostProcessing:=", False,
             "SpecifySystemPower:=", False]]
    for m in modes:
        mag, phs = weights.get(m, ("0W", "0deg"))
        ctxt.append(["Name:=", m, "Magnitude:=", mag, "Phase:=", phs])
    hfss.osolution.EditSources(ctxt)


# ---------------------------------------------------------------- far field
def fetch_ff(hfss, expr, setup=None, freq_ghz=28.0):
    """Fetch one far-field expression over the full 3D sphere.

    ONE expression per call is mandatory on this AEDT version.
    Returns the raw AEDT solution-data object (or raises).
    """
    orep = hfss.post.oreportsetup
    setups = [setup] if setup else []
    adaptive = getattr(hfss, "nominal_adaptive", None)
    if adaptive and adaptive not in setups:
        setups.append(adaptive)
    if SOLUTION not in setups:
        setups.append(SOLUTION)
    last = None
    for s in setups:
        sweeps = ["Theta:=", ["All"], "Phi:=", ["All"]]
        if "LastAdaptive" in (s or ""):
            sweeps += ["Freq:=", ["All"]]
        else:
            sweeps += ["Freq:=", [f"{freq_ghz}GHz"]]
        try:
            out = list(orep.GetSolutionDataPerVariation(
                "Far Fields", s, ["Context:=", "3D"], sweeps, [expr]))
            if out:
                return out[0]
            last = ValueError(f"no data for {expr} on {s}")
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise last if last else ValueError(f"far-field fetch failed: {expr}")


def ff_points(data, expr):
    """Aligned (theta_deg[i], phi_deg[i], real[i], imag[i]) arrays.

    Theta arrives per-point in radians (inner loop); Phi arrives as the
    unique axis, so the phi array is rebuilt by index.  Imag is absent
    for real-only (dB) expressions and falls back to zeros.
    """
    th = [math.degrees(v) for v in data.GetSweepValues("Theta")]
    phu = [math.degrees(v) for v in data.GetSweepValues("Phi")]
    re = [float(v) for v in data.GetRealDataValues(expr)]
    try:
        im = [float(v) for v in data.GetImagDataValues(expr)]
    except Exception:  # noqa: BLE001 - dB forms are real-only
        im = [0.0] * len(re)
    if len(th) != len(re):
        raise ValueError(f"theta/data length mismatch: {len(th)} vs "
                         f"{len(re)}")
    if len(phu) == len(re):
        ph = phu
    else:
        ntheta = len(th) // len(phu)
        if ntheta * len(phu) != len(th):
            raise ValueError(f"grid not rectangular: {len(th)} points, "
                             f"{len(phu)} phi values")
        ph = [phu[i // ntheta] for i in range(len(th))]
    return th, ph, re, im


def extract_ff(hfss, exprs=("dB(RealizedGainTotal)", "dB(GainTotal)",
                            "dB(DirTotal)")):
    """All-sources-on 3D patterns at 28 GHz.  Returns dict of arrays."""
    set_sources(hfss, None)                     # every port 1W / 0deg
    out = {}
    ref = None
    for e in exprs:
        d = fetch_ff(hfss, e)
        th, ph, re, im = ff_points(d, e)
        if ref is None:
            ref = (th, ph)
            out["theta"], out["phi"] = th, ph
        elif (th, ph) != ref:
            raise ValueError(f"grid misalignment for {e}")
        out[e] = re
    return out


# --------------------------------------------------------------- s-params
def extract_sparams(hfss, solution=SOLUTION):
    """16 S-param traces (dB) + frequency axis (Hz) from the sweep."""
    exprs = [f"S({i},{j})" for i in range(1, 5) for j in range(1, 5)]
    sol = hfss.post.get_solution_data(expressions=exprs,
                                      setup_sweep_name=solution)
    freqs = [float(f) for f in sol.primary_sweep_values]
    if freqs and max(freqs) < 1e6:              # came back in GHz
        freqs = [f * 1e9 for f in freqs]
    traces = {}
    for i in range(1, 5):
        for j in range(1, 5):
            traces[f"S{i}{j}"] = [float(v)
                                  for v in sol.data_db20(f"S({i},{j})")]
    return freqs, traces


def bandwidth_pct(freqs, trace, i_ref, threshold_db):
    """Contiguous -threshold dB bandwidth around i_ref -> (Hz, %, edges)."""
    if i_ref is None or trace[i_ref] >= threshold_db:
        return None, None, None
    lo = i_ref
    while lo > 0 and trace[lo - 1] < threshold_db:
        lo -= 1
    hi = i_ref
    while hi < len(trace) - 1 and trace[hi + 1] < threshold_db:
        hi += 1
    bw = freqs[hi] - freqs[lo]
    return bw, bw / F0_HZ * 100.0, (freqs[lo], freqs[hi])


# ------------------------------------------------------------ pattern math
def _ang_dist(th1, ph1, th2, ph2):
    """Great-circle distance (deg) between two sphere directions."""
    a = math.radians(th1)
    b = math.radians(th2)
    d = math.radians(ph2 - ph1)
    c = (math.sin(a) * math.sin(b) * math.cos(d)
         + math.cos(a) * math.cos(b))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _cone_max(vals, th, ph, peak_th, peak_ph, cone_deg=SLL_CONE_DEG):
    """Max value (dB) outside a cone around the peak -> sidelobe level."""
    best = None
    for i, v in enumerate(vals):
        if _ang_dist(th[i], ph[i], peak_th, peak_ph) > cone_deg:
            if best is None or v > best:
                best = v
    return best


def _cuts(th, ph, vals, phi_target):
    """Principal-plane cut (theta sweep at fixed phi) -> sorted [(th, v)]."""
    return sorted((th[i], vals[i]) for i in range(len(vals))
                  if abs(abs(ph[i]) - phi_target) < 1e-6)


def _cut_stats(cut, target_theta=0.0):
    if not cut:
        return None
    pth, pv = max(cut, key=lambda p: p[1])
    side = [v for t, v in cut if abs(t - pth) > SLL_CONE_DEG]
    sll = (max(side) - pv) if side else None
    return {
        "peak_db": round(pv, 2),
        "peak_theta_deg": round(pth, 2),
        "sll_db": round(sll, 2) if sll is not None else None,
        "pointing_error_deg": round(abs(pth - target_theta), 2),
    }


# -------------------------------------------------------------- metrics
def compute_metrics(freqs, traces, ff):
    """Fold S-param traces + on-sphere patterns into the metric table."""
    m = {}
    finite_all = []
    offdiag = [f"S{i}{j}" for i in range(1, 5) for j in range(1, 5)
               if i != j]

    # ---- S11 / bandwidth: worst port at 28 GHz
    i28 = None
    if freqs:
        finite = [i for i, v in enumerate(traces["S11"])
                  if v is not None and not math.isnan(v)]
        finite_all = finite
        if finite:
            i28 = min(finite, key=lambda k: abs(freqs[k] - F0_HZ))
    per_port = {}
    worst_s11 = None
    worst_bw = None
    worst_bw_info = None
    for p in range(1, 5):
        tr = traces[f"S{p}{p}"]
        s11 = tr[i28] if i28 is not None else None
        fin = [v for v in tr if v is not None and not math.isnan(v)]
        bw, pct, edges = bandwidth_pct(freqs, tr, i28, -10.0)
        if pct is None:                    # not below threshold at 28 GHz
            bw, pct, edges = None, 0.0, None
        per_port[p] = {"s11_at_28_db": round(s11, 2) if s11 is not None
                       else None,
                       "bw10_pct": round(pct, 2),
                       "bw10_ghz": round(bw / 1e9, 4) if bw else 0.0}
        if s11 is not None and (worst_s11 is None or s11 > worst_s11):
            worst_s11 = s11
        if pct is not None and (worst_bw is None or pct < worst_bw):
            worst_bw = pct
            worst_bw_info = (bw, pct, edges)
        if fin:
            smin = min(fin)
            fi = tr.index(smin)
            key = f"s{p}{p}_min"
            m[key + "_db"] = round(smin, 2)
            m[key + "_freq_ghz"] = round(freqs[fi] / 1e9, 4)

    m["s11_at_28_db"] = round(worst_s11, 2) if worst_s11 is not None \
        else None
    m["s11_per_port_at_28_db"] = per_port
    if worst_bw_info and worst_bw_info[0]:
        bw, pct, edges = worst_bw_info
        m["bw10_pct"] = round(pct, 2)
        m["bw10_ghz"] = round(bw / 1e9, 4)
        m["bw10_edges_ghz"] = [round(e / 1e9, 4) for e in edges]
    else:
        m["bw10_pct"] = 0.0
        m["bw10_ghz"] = 0.0
        m["bw10_edges_ghz"] = None

    # ---- isolation
    if i28 is not None:
        vals28 = {p: traces[p][i28] for p in offdiag
                  if not math.isnan(traces[p][i28])}
        m["isolation_at_28_db"] = round(-max(vals28.values()), 2) \
            if vals28 else None
        m["isolation_pairs_at_28_db"] = {k: round(v, 2)
                                         for k, v in sorted(vals28.items())}
    band = [v for p in offdiag for v in traces[p]
            if v is not None and not math.isnan(v)]
    m["isolation_worst_band_db"] = round(-max(band), 2) if band else None
    m["sweep_finite_points"] = len(finite_all)
    m["sweep_total_points"] = len(freqs)

    # ---- far field (all sources on)
    if ff:
        th, ph = ff["theta"], ff["phi"]
        rg = ff["dB(RealizedGainTotal)"]
        gain = ff.get("dB(GainTotal)")
        dirv = ff.get("dB(DirTotal)")
        i_pk = max(range(len(rg)), key=lambda i: rg[i])
        m["peak_realized_gain_db"] = round(rg[i_pk], 2)
        m["peak_theta_deg"] = round(th[i_pk], 2)
        m["peak_phi_deg"] = round(ph[i_pk], 2)
        if gain:
            m["peak_gain_db"] = round(max(gain), 2)
        if dirv:
            m["peak_directivity_db"] = round(max(dirv), 2)
        if gain and dirv:
            # radiation efficiency is sphere-constant; read it at the peak
            eff = 10 ** ((gain[i_pk] - dirv[i_pk]) / 10.0) * 100.0
            m["radiation_eff_pct"] = round(eff, 2)
            m["mismatch_loss_db"] = round(rg[i_pk] - gain[i_pk], 2)
        # 3D sidelobe level (20 deg cone exclusion around the peak)
        sll_ref = _cone_max(rg, th, ph, th[i_pk], ph[i_pk])
        m["sll_3d_db"] = round(sll_ref - rg[i_pk], 2) \
            if sll_ref is not None else None
        # principal-plane cuts (broadside target theta = 0)
        c0 = _cut_stats(_cuts(th, ph, rg, 0.0))
        c90 = _cut_stats(_cuts(th, ph, rg, 90.0))
        m["cut_phi0"] = c0
        m["cut_phi90"] = c90
        errs = [c["pointing_error_deg"] for c in (c0, c90) if c]
        m["pointing_err_deg"] = max(errs) if errs else None
    return m


# ---------------------------------------------------------- scan analysis
def element_patterns(hfss, ports):
    """Complex rETheta/rEPhi for each port excited alone (1W / 0deg)."""
    pats = {}
    th = ph = None
    for p in ports:
        set_sources(hfss, {f"{p}:1": ("1W", "0deg")})
        dte = fetch_ff(hfss, "rETheta")
        t1, p1, r1, i1 = ff_points(dte, "rETheta")
        dph = fetch_ff(hfss, "rEPhi")
        t2, p2, r2, i2 = ff_points(dph, "rEPhi")
        if th is None:
            th, ph = t1, p1
        pats[p] = {"Et": [complex(r, i) for r, i in zip(r1, i1)],
                   "Ep": [complex(r, i) for r, i in zip(r2, i2)]}
    return th, ph, pats


def _combine(pats, weights):
    """Linear superposition of element patterns with complex weights."""
    n = len(next(iter(pats.values()))["Et"])
    et = [0j] * n
    ep = [0j] * n
    for port, w in weights.items():
        pa = pats[port]
        for i in range(n):
            et[i] += w * pa["Et"][i]
            ep[i] += w * pa["Ep"][i]
    return et, ep


def _pat_db(et, ep):
    return [10.0 * math.log10(abs(a) ** 2 + abs(b) ** 2)
            if (abs(a) ** 2 + abs(b) ** 2) > 0 else -300.0
            for a, b in zip(et, ep)]


def scan_pair(hfss, elems, plane_phi, steers=(45.0, -45.0), f_ghz=28.0):
    """Scan analysis for one 2-element pair via exact source combination.

    elems      : [(port, position_mm)] along the scan axis
    plane_phi  : phi of the scan plane (0 -> x-z, 90 -> y-z)
    steers     : steer angles (deg) from broadside

    Returns {"broadside_peak_db", "k0", "steers": {angle: {...}}}.
    k0 converts combined |E|^2 (dB) to absolute realized gain for the
    pair-on (2 W incident) reference; scanned peaks reuse it because the
    total incident power stays at 2 W for phase-only tapers.
    """
    ports = [p for p, _ in elems]
    th, ph, pats = element_patterns(hfss, ports)

    # broadside reference: both ports 1 W / 0 deg, linear sum
    w_broad = {p: complex(1.0) for p in ports}
    et, ep = _combine(pats, w_broad)
    pat_broad = _pat_db(et, ep)
    i_pk = max(range(len(pat_broad)), key=lambda i: pat_broad[i])
    broad_peak = pat_broad[i_pk]
    sll_b = _cone_max(pat_broad, th, ph, th[i_pk], ph[i_pk])

    # absolute calibration from the direct pair-on realized-gain fetch
    set_sources(hfss, {f"{p}:1": ("1W", "0deg") for p in ports})
    d = fetch_ff(hfss, "dB(RealizedGainTotal)")
    _, _, rg, _ = ff_points(d, "dB(RealizedGainTotal)")
    k0 = max(rg) - broad_peak

    pos_ref = min(pos for _, pos in elems)
    out = {"plane_phi": plane_phi,
           "broadside_peak_db": round(broad_peak + k0, 2),
           "broadside_theta_deg": round(th[i_pk], 2),
           "broadside_phi_deg": round(ph[i_pk], 2),
           "broadside_sll_db": round(sll_b - broad_peak, 2)
           if sll_b is not None else None,
           "k0": round(k0, 3),
           "steers": {}}
    for steer in steers:
        u = math.sin(math.radians(steer))
        weights = {}
        for p, pos in elems:
            weights[p] = complex(math.cos(-K_RAD_MM * (pos - pos_ref) * u),
                                 math.sin(-K_RAD_MM * (pos - pos_ref) * u))
        et, ep = _combine(pats, weights)
        pat = _pat_db(et, ep)
        j = max(range(len(pat)), key=lambda i: pat[i])
        peak = pat[j] + k0
        sll_ref = _cone_max(pat, th, ph, th[j], ph[j])
        intended = (abs(steer), plane_phi if steer >= 0
                    else (plane_phi + 180) % 360)
        out["steers"][str(int(steer))] = {
            "peak_gain_db": round(peak, 2),
            "scan_loss_db": round(out["broadside_peak_db"] - peak, 2),
            "peak_theta_deg": round(th[j], 2),
            "peak_phi_deg": round(ph[j], 2),
            "pointing_error_deg": round(
                _ang_dist(th[j], ph[j], intended[0],
                          intended[1] if intended[1] <= 180
                          else intended[1] - 360), 2),
            "sll_db": round(sll_ref - pat[j], 2)
            if sll_ref is not None else None,
        }
    return out


# ---------------------------------------------------------------- scoring
def score(metrics):
    """Violation sum in natural units (0 = all targets met).

    Returns (pass_count, total_violation, details).  ``max`` targets do
    not contribute violations; missing data counts as a large penalty
    so incomplete runs never outrank complete ones.
    """
    details = {}
    passes = 0
    total = 0.0
    for key, (op, tgt) in TARGETS.items():
        val = metrics.get(key)
        if op == "max":
            details[key] = {"value": val, "target": "max",
                            "verdict": "info" if val is not None
                            else "no data"}
            continue
        if val is None:
            details[key] = {"value": None, "target": tgt,
                            "verdict": "no data"}
            total += 1000.0
            continue
        if op == "<=":
            viol = max(0.0, val - tgt)
            ok = val <= tgt
        else:
            viol = max(0.0, tgt - val)
            ok = val >= tgt
        passes += 1 if ok else 0
        total += viol
        details[key] = {"value": val, "target": tgt,
                        "verdict": "PASS" if ok else "FAIL",
                        "violation": round(viol, 3)}
    return passes, round(total, 3), details


def rank_key(entry):
    """Sort key: most passes, least violation, highest gain (desc)."""
    gain = entry.get("gain")
    if gain is None:
        gain = (entry.get("metrics") or {}).get("peak_realized_gain_db")
    return (-entry.get("passes", 0), entry.get("violation", 1e9),
            -(gain if isinstance(gain, (int, float)) else -1e9))


def print_table(details):
    lines = [f"{'metric':26} {'value':>10} {'target':>10}   verdict"]
    for key in TARGETS:
        d = details.get(key, {})
        val = d.get("value")
        tgt = d.get("target")
        tgt_s = "max" if tgt == "max" else (
            f"<= {tgt:g}" if isinstance(tgt, (int, float)) else str(tgt))
        if isinstance(tgt, (int, float)) and TARGETS[key][0] == ">=":
            tgt_s = f">= {tgt:g}"
        val_s = f"{val:.2f}" if isinstance(val, (int, float)) else str(val)
        lines.append(f"{key:26} {val_s:>10} {tgt_s:>10}   "
                     f"{d.get('verdict', '?')}")
    return "\n".join(lines)
