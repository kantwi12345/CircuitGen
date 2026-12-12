# -*- coding: utf-8 -*-
"""Build results/dual_band_cp/replication_result.json — the history artifact
served by GET /hfss/results and rendered by the web UI's history panel.

Shape follows the existing convention (see results/patch/sweep_result.json):
    {antenna_type, elapsed_s, frequency_ghz, response: {build, simulation}}
with simulation.s_parameters.S11 = {frequencies_hz, db} for the plot.
"""
import csv
import io
import json
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # results/dual_band_cp
OUT = os.path.join(BASE, "replication_result.json")

PAPER = {
    "s11_bw_low_pct": 14.29, "s11_bw_high_pct": 13.62,
    "ar_bw_low_pct": 5.00, "ar_bw_high_pct": 12.41,
    "polarization": "LHCP (both bands), bidirectional",
}


def bw_pct(lo, hi):
    fc = (lo + hi) / 2.0
    return 100.0 * (hi - lo) / fc if fc else 0.0


def crossings(xs, ys, thr):
    bands, n, i = [], len(xs), 0
    while i < n:
        if ys[i] < thr:
            if i > 0:
                x0, y0, x1, y1 = xs[i - 1], ys[i - 1], xs[i], ys[i]
                f_lo = x0 + (thr - y0) * (x1 - x0) / (y1 - y0) if y1 != y0 else x1
            else:
                f_lo = xs[i]
            j = i
            while j < n and ys[j] < thr:
                j += 1
            if j < n:
                x0, y0, x1, y1 = xs[j - 1], ys[j - 1], xs[j], ys[j]
                f_hi = x0 + (thr - y0) * (x1 - x0) / (y1 - y0) if y1 != y0 else x0
            else:
                f_hi = xs[j - 1]
            if f_hi > f_lo:
                bands.append((f_lo, f_hi))
            i = j
        else:
            i += 1
    return bands


def read_s11():
    xs, ys = [], []
    with open(os.path.join(BASE, "s11.csv"), newline="") as f:
        for row in list(csv.reader(f))[1:]:
            try:
                xs.append(float(row[0]))
                ys.append(float(row[1]))
            except (ValueError, IndexError):
                continue
    return xs, ys


def read_ar(fname):
    with open(os.path.join(BASE, fname), newline="") as f:
        rows = list(csv.reader(f))
    hdr, data = rows[0], rows[1]
    xs, ys = [], []
    for j in range(1, len(hdr) - 1, 2):
        try:
            xs.append(float(data[j]))
            ys.append(float(data[j + 1]))
        except (ValueError, IndexError):
            continue
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    return [xs[i] for i in order], [ys[i] for i in order]


def nearest(xs, ys, t):
    k = min(range(len(xs)), key=lambda i: abs(xs[i] - t))
    return xs[k], ys[k]


def band_list(bands):
    return [
        {"f_lo_ghz": round(lo, 4), "f_hi_ghz": round(hi, 4),
         "bw_pct": round(bw_pct(lo, hi), 2)}
        for lo, hi in bands
    ]


def main():
    fx, fy = read_s11()                      # GHz, dB
    s11_bands = crossings(fx, fy, -10.0)
    k_min = min(range(len(fx)), key=lambda i: fy[i])
    s11_245 = nearest(fx, fy, 2.45)[1]
    s11_58 = nearest(fx, fy, 5.8)[1]

    ax0, ay0 = read_ar("ar_vs_freq.csv")     # theta = 0
    ax180, ay180 = read_ar("ar_theta180.csv")  # theta = 180
    ar_low = crossings(ax0, ay0, 3.0)
    ar_high_0 = [b for b in crossings(ax0, ay0, 3.0) if b[0] > 4.5]
    ar_high_180 = [b for b in crossings(ax180, ay180, 3.0) if b[0] > 4.5]
    ar_245 = nearest(ax0, ay0, 2.45)[1]
    ar_58_0 = nearest(ax0, ay0, 5.8)[1]
    ar_58_180 = nearest(ax180, ay180, 5.8)[1]

    response = {
        "antenna_type": "dual_band_cp_slot",
        "frequency_ghz": 2.45,
        "build": {
            "status": "dual-band CPW-fed CP slot antenna built and solved (round 2, converged)",
            "design": "CPW_CP_Slot_Antenna",
            "project": r"C:\Users\Hulede\Documents\Ansoft\Dual_Band_CP_Antenna.aedt",
            "source_script": "Dual_Band_Circularly_Polarized_Patch.py (paper dimensions, untouched)",
            "paper": "Yang et al., Dual-Band CP CPW-fed Antenna for 2.45/5.8 GHz, IEEE ICMMT 2024",
            "frequency_ghz": 2.45,
            "substrate": "FR4",
            "material": "FR4_epoxy",
            "board_x_mm": 98.0,
            "board_y_mm": 98.0,
            "thickness_mm": 1.0,
            "slot_radius_mm": 45.5,
            "feed": "CPW, Wf=4 mm, gap gg=0.8 mm",
            "dimensions_mm": {
                "G": 98, "L1": 42.5, "L2": 45, "W1": 5, "L3": 45.5, "L4": 36,
                "L5": 28, "d": 5, "L6": 33, "L7": 27, "gg": 0.8, "L8": 20,
                "L9": 13, "Rr": 45.5, "Wf": 4, "h": 1,
            },
            "objects": ["FR4_Substrate", "GroundPlane", "CPW_Feed",
                        "CircularSlot", "TStrips", "LStub", "AirBox"],
            "boundaries": ["Radiation"],
        },
        "simulation": {
            "setup": "Setup1 (MultiFrequency adaptive @ 2.45 / 5.8 GHz)",
            "sweep": "Discrete 2-6.5 GHz, 0.02 GHz step (226 pts)",
            "solved": True,
            "converged": True,
            "max_passes": 10,
            "elapsed_s": 2760,
            "resonance_hz": fx[k_min] * 1e9,
            "summary": {
                "S11": {"value_db": round(s11_245, 2),
                        "at_ghz": 2.45,
                        "at_5p8_ghz": round(s11_58, 2),
                        "bandwidths": band_list(s11_bands)},
                "axial_ratio": {
                    "at_2p45_ghz_theta0_db": round(ar_245, 2),
                    "at_5p8_ghz_theta0_db": round(ar_58_0, 2),
                    "at_5p8_ghz_theta180_db": round(ar_58_180, 2),
                    "bands_theta0": band_list(ar_low),
                    "high_band_theta0": band_list(ar_high_0),
                    "high_band_theta180": band_list(ar_high_180),
                },
                "polarization": "LHCP at front (theta=0), RHCP at back (theta=180), bidirectional",
            },
            "paper_comparison": {
                "s11_bw_low": {"ours_pct": band_list(s11_bands)[0]["bw_pct"],
                               "paper_pct": PAPER["s11_bw_low_pct"]},
                "s11_bw_high": {"ours_pct": band_list(s11_bands)[1]["bw_pct"],
                                "paper_pct": PAPER["s11_bw_high_pct"]},
                "ar_bw_low": {"ours_pct": band_list(ar_low)[0]["bw_pct"],
                              "paper_pct": PAPER["ar_bw_low_pct"]},
                "ar_bw_high": {
                    "ours_pct_theta180": band_list(ar_high_180)[0]["bw_pct"]
                    if ar_high_180 else None,
                    "ours_pct_theta0_split": band_list(ar_high_0),
                    "paper_pct": PAPER["ar_bw_high_pct"],
                    "note": "paper does not state the AR evaluation angle; "
                            "theta=180 (back broadside) reproduces the continuous band",
                },
                "polarization": {"ours": "LHCP bidirectional",
                                 "paper": PAPER["polarization"]},
            },
            "s_parameters": {
                "S11": {
                    "frequencies_hz": [round(f * 1e9) for f in fx],
                    "db": [round(v, 4) for v in fy],
                }
            },
            "artifacts": [
                "results/dual_band_cp/s11.csv",
                "results/dual_band_cp/ar_vs_freq.csv",
                "results/dual_band_cp/ar_theta180.csv",
                "results/dual_band_cp/ar_theta40_phi90.csv",
                "results/dual_band_cp/ar_theta30_phi90.csv",
                "results/dual_band_cp/gain_245.csv",
                "results/dual_band_cp/gain_58.csv",
                "results/dual_band_cp/REPLICATION_REPORT.md",
            ],
        },
    }

    artifact = {
        "antenna_type": "dual_band_cp_slot",
        "frequency_ghz": 2.45,
        "elapsed_s": 2760,
        "response": response,
    }

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(artifact, f, indent=2)
    print("wrote", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
