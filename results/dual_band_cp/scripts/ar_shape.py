import csv
import io
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

path = r"C:\CircuitGen\results\dual_band_cp\ar_vs_freq.csv"
with open(path, newline="") as f:
    rows = list(csv.reader(f))
hdr, data = rows[0], rows[1]

pairs = []
for j in range(1, len(hdr) - 1, 2):
    try:
        fv = float(data[j])
        av = float(data[j + 1])
    except (ValueError, IndexError):
        print("MISSING/EMPTY at column j=%d header=%r value=%r" % (j, hdr[j], data[j] if j < len(data) else "OOR"))
        continue
    pairs.append((fv, av))

# missing frequency detection
allf = [p[0] for p in pairs]
expected = [round(2.0 + 0.02 * i, 2) for i in range(226)]
missing = [f for f in expected if f not in [round(x, 2) for x in allf]]
print("missing freqs:", missing)

print("\nAR around low band (2.30 - 2.55):")
for f, a in pairs:
    if 2.30 <= f <= 2.55:
        print("  %.2f GHz : %.2f dB" % (f, a))

print("\nAR around high band (5.40 - 6.20):")
for f, a in pairs:
    if 5.40 <= f <= 6.20:
        print("  %.2f GHz : %.2f dB" % (f, a))
