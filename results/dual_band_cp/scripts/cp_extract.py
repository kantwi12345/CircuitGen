# -*- coding: utf-8 -*-
"""Extract S11 / axial-ratio / CP-gain from Dual_Band_CP_Antenna.aedt,
compute bandwidths, and compare against the IEEE ICMMT 2024 paper targets:
    S11 (-10 dB) BW : 14.29% @2.45 GHz band, 13.62% @5.8 GHz band
    AR  ( 3 dB) BW  : 5.00%  @2.45 GHz band, 12.41% @5.8 GHz band
    Polarization    : LHCP dominant at both bands (bidirectional patterns)
"""
import io
import os
import sys
import traceback

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PROJECT = r"C:\Users\Hulede\Documents\Ansoft\Dual_Band_CP_Antenna.aedt"
DESIGN = "CPW_CP_Slot_Antenna"
OUTDIR = r"C:\CircuitGen\results\dual_band_cp"
os.makedirs(OUTDIR, exist_ok=True)

# paper targets
PAPER = {
    "s11_bw_low": 14.29, "s11_bw_high": 13.62,
    "ar_bw_low": 5.00, "ar_bw_high": 12.41,
}


def open_hfss():
    try:
        from ansys.aedt.core import Hfss
    except ImportError:
        from pyaedt import Hfss
    return Hfss(project=PROJECT, design=DESIGN, non_graphical=True,
                new_desktop=True)


def export_reports(hfss):
    rep = hfss.oreportsetup
    try:
        names = list(rep.GetReportDefinitions())
    except Exception as e:
        print("  (GetReportDefinitions unavailable: %s)" % e)
        names = None
    print("Reports in project:", names)
    exported = {}
    wanted = {
        "S11": "s11.csv",
        "Axial Ratio vs Freq": "ar_vs_freq.csv",
        "CP Gain 2.45GHz": "gain_245.csv",
        "CP Gain 5.8GHz": "gain_58.csv",
    }
    for rname, fname in wanted.items():
        if names is not None and rname not in names:
            print("  !! missing report:", rname)
            continue
        path = os.path.join(OUTDIR, fname)
        try:
            rep.ExportToFile(rname, path)
        except Exception as e:
            print("  !! export failed for %s: %s" % (rname, e))
            continue
        exported[rname] = path
        print("  exported", rname, "->", path)
    return exported


def read_csv(path):
    """Return (headers, rows) — robust to comma/tab and quoted AEDT exports."""
    rows = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            for sep in (",", "\t", ";"):
                if sep in line:
                    parts = [p.strip().strip('"') for p in line.split(sep)]
                    break
            else:
                parts = [line.strip('"')]
            rows.append(parts)
    # header = first row containing a non-numeric cell
    hdr_i = 0
    for i, r in enumerate(rows):
        try:
            float(r[0])
        except (ValueError, IndexError):
            hdr_i = i
            if i > 0 or len(rows) > 1:
                # keep first non-numeric row as header
                break
    headers = rows[hdr_i]
    data = []
    for r in rows[hdr_i + 1:]:
        try:
            data.append([float(x) for x in r[:len(headers)]])
        except (ValueError, TypeError):
            continue
    return headers, data


def crossings(data, x_i, y_i, thr, below=True):
    """Find contiguous bands where y crosses threshold; return list of
    (f_lo, f_hi) band edges via linear interpolation."""
    bands = []
    n = len(data)
    i = 0
    while i < n:
        v = data[i][y_i]
        if (v < thr) if below else (v > thr):
            # band starts at i (or interpolated from i-1)
            if i > 0:
                x0, y0 = data[i - 1][x_i], data[i - 1][y_i]
                x1, y1 = data[i][x_i], data[i][y_i]
                if y1 != y0:
                    f_lo = x0 + (thr - y0) * (x1 - x0) / (y1 - y0)
                else:
                    f_lo = x1
            else:
                f_lo = data[i][x_i]
            j = i
            while j < n and ((data[j][y_i] < thr) if below else (data[j][y_i] > thr)):
                j += 1
            if j < n:
                x0, y0 = data[j - 1][x_i], data[j - 1][y_i]
                x1, y1 = data[j][x_i], data[j][y_i]
                if y1 != y0:
                    f_hi = x0 + (thr - y0) * (x1 - x0) / (y1 - y0)
                else:
                    f_hi = x0
            else:
                f_hi = data[j - 1][x_i]
            if f_hi > f_lo:
                bands.append((f_lo, f_hi))
            i = j
        else:
            i += 1
    return bands


def bw_pct(f_lo, f_hi):
    fc = (f_lo + f_hi) / 2.0
    return 100.0 * (f_hi - f_lo) / fc if fc else 0.0


def nearest(data, x_i, target, y_i):
    best = min(data, key=lambda r: abs(r[x_i] - target))
    return best[x_i], best[y_i]


def main():
    print("=" * 70)
    print("DUAL-BAND CP ANTENNA — extraction & paper comparison")
    print("=" * 70)

    hfss = open_hfss()
    try:
        exported = export_reports(hfss)
    finally:
        try:
            hfss.release_desktop()
        except Exception:
            pass

    # ---- S11 ----
    print("\n--- S11 (dB) ---")
    if "S11" in exported:
        h, d = read_csv(exported["S11"])
        print("headers:", h)
        bands = crossings(d, 0, 1, -10.0, below=True)
        for k, (lo, hi) in enumerate(bands):
            print("  band %d: %.3f - %.3f GHz  (BW %.2f%%)" %
                  (k + 1, lo, hi, bw_pct(lo, hi)))
        for f in (2.45, 5.8):
            fx, v = nearest(d, 0, f, 1)
            print("  S11 @ %.2f GHz = %.2f dB" % (f, v))
        # save parsed
        with open(os.path.join(OUTDIR, "s11_bands.txt"), "w") as f:
            for lo, hi in bands:
                f.write("%.4f %.4f %.2f\n" % (lo, hi, bw_pct(lo, hi)))

    # ---- Axial ratio ----
    print("\n--- Axial Ratio (dB) ---")
    if "Axial Ratio vs Freq" in exported:
        h, d = read_csv(exported["Axial Ratio vs Freq"])
        print("headers:", h)
        bands = crossings(d, 0, 1, 3.0, below=True)
        for k, (lo, hi) in enumerate(bands):
            print("  AR band %d: %.3f - %.3f GHz  (BW %.2f%%)" %
                  (k + 1, lo, hi, bw_pct(lo, hi)))
        for f in (2.45, 5.8):
            fx, v = nearest(d, 0, f, 1)
            print("  AR @ %.2f GHz = %.2f dB" % (f, v))
        with open(os.path.join(OUTDIR, "ar_bands.txt"), "w") as f:
            for lo, hi in bands:
                f.write("%.4f %.4f %.2f\n" % (lo, hi, bw_pct(lo, hi)))

    # ---- CP gain patterns ----
    for key, fname, freq in (("CP Gain 2.45GHz", "gain_245.csv", 2.45),
                             ("CP Gain 5.8GHz", "gain_58.csv", 5.8)):
        print("\n--- %s ---" % key)
        if key not in exported:
            continue
        h, d = read_csv(exported[key])
        print("headers:", h)
        # find RHCP / LHCP columns
        try:
            r_i = next(i for i, c in enumerate(h) if "RHCP" in c and "LHCP" not in c)
            l_i = next(i for i, c in enumerate(h) if "LHCP" in c)
        except StopIteration:
            print("  RHCP/LHCP columns not found")
            continue
        rmax = max(r_i and row[r_i] or row[r_i] for row in d)
        lmax = max(row[l_i] for row in d)
        print("  peak RHCP = %.2f dB, peak LHCP = %.2f dB  -> dominant: %s"
              % (rmax, lmax, "RHCP" if rmax > lmax else "LHCP"))

    # ---- summary vs paper ----
    print("\n" + "=" * 70)
    print("COMPARISON vs PAPER (IEEE ICMMT 2024)")
    print("=" * 70)
    print("Paper: S11 BW = 14.29%% / 13.62%%, AR BW = 5.00%% / 12.41%%, LHCP both bands")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
