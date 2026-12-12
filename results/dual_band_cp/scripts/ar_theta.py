import csv
import io
import math
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

def ar_from_gains(gr, gl):
    """AR (dB) from RHCP/LHCP linear powers (dB inputs)."""
    pr, pl = 10 ** (gr / 10.0), 10 ** (gl / 10.0)
    sr, sl = math.sqrt(pr), math.sqrt(pl)
    num, den = sr + sl, abs(sr - sl)
    if den < 1e-12:
        return 0.0
    return 20 * math.log10(num / den)

for fname, freq in (("gain_245.csv", 2.45), ("gain_58.csv", 5.8)):
    path = r"C:\CircuitGen\results\dual_band_cp" + "\\" + fname
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    print("=" * 60)
    print("AR(theta) at %.2f GHz  (from RHCP/LHCP pattern cuts)" % freq)
    print("%6s %10s %10s %10s   %s" % ("theta", "RHCP@0", "LHCP@0", "AR phi0", "AR phi90"))
    for r in rows[1:]:
        try:
            th = float(r[0])
            r0, r90, l0, l90 = (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        except (ValueError, IndexError):
            continue
        if th > 180:
            continue  # only front hemisphere + back
        ar0 = ar_from_gains(r0, l0)
        ar90 = ar_from_gains(r90, l90)
        mark = ""
        if th == 0:
            mark = "  <- broadside (report cut)"
        print("%6.0f %10.2f %10.2f %10.2f %10.2f%s" % (th, r0, l0, ar0, ar90, mark))
