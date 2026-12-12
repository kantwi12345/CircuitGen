# -*- coding: utf-8 -*-
"""Parse AR + CP-gain exports (pivoted AEDT matrix format) and print the
full comparison against the IEEE ICMMT 2024 paper targets."""
import csv
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OUTDIR = r"C:\CircuitGen\results\dual_band_cp"

PAPER = {
    "s11_bw_low": 14.29, "s11_bw_high": 13.62,
    "ar_bw_low": 5.00, "ar_bw_high": 12.41,
}


def bw_pct(lo, hi):
    fc = (lo + hi) / 2.0
    return 100.0 * (hi - lo) / fc if fc else 0.0


def crossings(xs, ys, thr):
    """Contiguous bands where ys < thr, edges via linear interpolation."""
    bands = []
    n = len(xs)
    i = 0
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


def nearest(xs, ys, t):
    k = min(range(len(xs)), key=lambda i: abs(xs[i] - t))
    return xs[k], ys[k]


# ---------------- S11 ----------------
print("=" * 72)
print("S11 (-10 dB bandwidths)")
s11_path = os.path.join(OUTDIR, "s11.csv")
s11_bands = []
with open(s11_path, newline="") as f:
    rows = list(csv.reader(f))
xs, ys = [], []
for r in rows[1:]:
    try:
        xs.append(float(r[0]))
        ys.append(float(r[1]))
    except (ValueError, IndexError):
        continue
s11_bands = crossings(xs, ys, -10.0)
for k, (lo, hi) in enumerate(s11_bands):
    print("  band %d: %.3f - %.3f GHz  BW = %.2f%%" % (k + 1, lo, hi, bw_pct(lo, hi)))
for t in (2.45, 5.8):
    fx, v = nearest(xs, ys, t)
    print("  S11 @ %.2f GHz = %.2f dB" % (t, v))

# ---------------- Axial ratio (pivoted matrix: 1 data row) ----------------
print("=" * 72)
print("Axial Ratio (3 dB bandwidths, Theta = 0 deg)")
ar_path = os.path.join(OUTDIR, "ar_vs_freq.csv")
with open(ar_path, newline="") as f:
    rows = list(csv.reader(f))
hdr, data = rows[0], rows[1]
ax, ay = [], []
for j in range(1, len(hdr) - 1, 2):          # column pairs (Freq, AR)
    try:
        fv = float(data[j])
        av = float(data[j + 1])
    except (ValueError, IndexError):
        continue
    ax.append(fv)
    ay.append(av)
order = sorted(range(len(ax)), key=lambda i: ax[i])
ax = [ax[i] for i in order]
ay = [ay[i] for i in order]
print("  points: %d (%.2f - %.2f GHz)" % (len(ax), ax[0], ax[-1]))
ar_bands = crossings(ax, ay, 3.0)
for k, (lo, hi) in enumerate(ar_bands):
    print("  AR band %d: %.3f - %.3f GHz  BW = %.2f%%" % (k + 1, lo, hi, bw_pct(lo, hi)))
for t in (2.45, 5.8):
    fx, v = nearest(ax, ay, t)
    print("  AR @ %.2f GHz = %.2f dB" % (t, v))
# AR minima near each band
for lo_t, hi_t, name in ((2.0, 3.5, "low"), (4.5, 6.5, "high")):
    idx = [i for i in range(len(ax)) if lo_t <= ax[i] <= hi_t]
    if idx:
        i_min = min(idx, key=lambda i: ay[i])
        print("  AR min in %s band: %.2f dB @ %.2f GHz" % (name, ay[i_min], ax[i_min]))

# ---------------- CP gain patterns ----------------
print("=" * 72)
print("CP gain patterns (peak over theta, phi = 0 / 90 cuts)")
for fname, freq in (("gain_245.csv", 2.45), ("gain_58.csv", 5.8)):
    with open(os.path.join(OUTDIR, fname), newline="") as f:
        rows = list(csv.reader(f))
    hdr = rows[0]
    th, rhcp0, rhcp90, lhcp0, lhcp90 = [], [], [], [], []
    for r in rows[1:]:
        try:
            th.append(float(r[0]))
            rhcp0.append(float(r[1]))
            rhcp90.append(float(r[2]))
            lhcp0.append(float(r[3]))
            lhcp90.append(float(r[4]))
        except (ValueError, IndexError):
            continue
    r_max = max(max(rhcp0), max(rhcp90))
    l_max = max(max(lhcp0), max(lhcp90))
    # theta of overall peak
    allv = [(v, th[i], "RHCP") for i, v in enumerate(rhcp0)]
    allv += [(v, th[i], "RHCP") for i, v in enumerate(rhcp90)]
    allv += [(v, th[i], "LHCP") for i, v in enumerate(lhcp0)]
    allv += [(v, th[i], "LHCP") for i, v in enumerate(lhcp90)]
    pk, pk_th, pk_pol = max(allv)
    # broadside values
    i0 = th.index(0.0) if 0.0 in th else 0
    print("  %.2f GHz: peak RHCP = %.2f dB, peak LHCP = %.2f dB -> dominant %s"
          % (freq, r_max, l_max, "RHCP" if r_max > l_max else "LHCP"))
    print("           overall peak = %.2f dB (%s) at theta = %.0f deg"
          % (pk, pk_pol, pk_th))
    print("           theta=0: RHCP %.2f / LHCP %.2f dB;  theta=180: RHCP %.2f / LHCP %.2f"
          % (rhcp0[i0], lhcp0[i0],
             rhcp0[th.index(180.0)] if 180.0 in th else float("nan"),
             lhcp0[th.index(180.0)] if 180.0 in th else float("nan")))

# ---------------- comparison ----------------
print("=" * 72)
print("COMPARISON vs PAPER (IEEE ICMMT 2024, Yang et al.)")
print("=" * 72)
if len(s11_bands) >= 2:
    b1 = bw_pct(*s11_bands[0])
    b2 = bw_pct(*s11_bands[1])
    print("S11 BW low : ours %.2f%%  vs paper %.2f%%   (diff %+.2f pp)"
          % (b1, PAPER["s11_bw_low"], b1 - PAPER["s11_bw_low"]))
    print("S11 BW high: ours %.2f%%  vs paper %.2f%%   (diff %+.2f pp)"
          % (b2, PAPER["s11_bw_high"], b2 - PAPER["s11_bw_high"]))
if len(ar_bands) >= 2:
    a1 = bw_pct(*ar_bands[0])
    a2 = bw_pct(*ar_bands[1])
    print("AR  BW low : ours %.2f%%  vs paper %.2f%%   (diff %+.2f pp)"
          % (a1, PAPER["ar_bw_low"], a1 - PAPER["ar_bw_low"]))
    print("AR  BW high: ours %.2f%%  vs paper %.2f%%   (diff %+.2f pp)"
          % (a2, PAPER["ar_bw_high"], a2 - PAPER["ar_bw_high"]))
elif len(ar_bands) == 1:
    a1 = bw_pct(*ar_bands[0])
    print("AR bands found: 1 -> %.3f-%.3f GHz (%.2f%%); paper expects 2 bands (5%% / 12.41%%)"
          % (ar_bands[0][0], ar_bands[0][1], a1))
else:
    print("AR: no band below 3 dB found at Theta=0")
