# -*- coding: utf-8 -*-
"""Parse the extra AR-vs-freq reports and print 3 dB bands vs paper (12.41% high band)."""
import csv
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUTDIR = r"C:\CircuitGen\results\dual_band_cp"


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


def parse_matrix(path):
    with open(path, newline="") as f:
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


files = [
    ("ar_theta180.csv", "theta=180 phi=0 (back broadside)"),
    ("ar_theta40_phi90.csv", "theta=40 phi=90"),
    ("ar_theta30_phi90.csv", "theta=30 phi=90"),
]
for fname, label in files:
    path = os.path.join(OUTDIR, fname)
    if not os.path.exists(path):
        print("MISSING:", fname)
        continue
    xs, ys = parse_matrix(path)
    print("=" * 70)
    print("AR @ %s   (%d pts)" % (label, len(xs)))
    for k, (lo, hi) in enumerate(crossings(xs, ys, 3.0)):
        print("  band %d: %.3f - %.3f GHz  BW = %.2f%%" % (k + 1, lo, hi, bw_pct(lo, hi)))
    # summary: total below-3 coverage in the high band 5.3-6.3
    idx = [i for i in range(len(xs)) if 5.3 <= xs[i] <= 6.3]
    below = [i for i in idx if ys[i] < 3.0]
    if idx:
        print("  high band (5.3-6.3): %d/%d pts below 3 dB, min %.2f dB @ %.2f GHz"
              % (len(below), len(idx),
                 min(ys[i] for i in idx), xs[min(idx, key=lambda i: ys[i])]))
    # value at 5.8
    k = min(range(len(xs)), key=lambda i: abs(xs[i] - 5.8))
    print("  AR @ 5.80 GHz = %.2f dB" % ys[k])
