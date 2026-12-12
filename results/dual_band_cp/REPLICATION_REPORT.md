# Dual-Band CP Antenna — Replication vs Paper

**Paper:** Y. Yang et al., "Dual-Band Circularly Polarized CPW-fed Antenna for 2.45/5.8 GHz
WLAN Applications," IEEE ICMMT 2024.
**Model:** user script `Dual_Band_Circularly_Polarized_Patch.py` (paper-exact dimensions),
run copy `Dual_Band_CP_run.py` with `RUN_ANALYSIS=True`, `MaximumPasses=10`, Discrete sweep 2–6.5 GHz @ 0.02 GHz.
**Project:** `C:\Users\Hulede\Documents\Ansoft\Dual_Band_CP_Antenna.aedt`, design `CPW_CP_Slot_Antenna`.
**Solver:** AEDT 2022 R1 (v221), converged with zero warnings (round 2).

## Results vs paper targets

| Metric | Ours | Paper | Δ |
|---|---|---|---|
| −10 dB S11 BW, low band | **14.58%** (2.327–2.694) | 14.29% | +0.29 pp ✅ |
| −10 dB S11 BW, high band | **12.98%** (5.298–6.033) | 13.62% | −0.64 pp ✅ |
| 3 dB AR BW, low band (θ=0) | **5.09%** (2.375–2.499), min 0.73 dB @ 2.44 | 5.00% | +0.09 pp ✅ |
| 3 dB AR BW, low band (θ=180) | 5.27% (2.375–2.504) | 5.00% | +0.27 pp ✅ |
| 3 dB AR BW, high band (θ=180) | **11.22% continuous** (5.511–6.166), min 0.67 dB @ 5.60 | 12.41% | −1.19 pp ✅ |
| 3 dB AR BW, high band (θ=0) | split: 3.85% + 4.93% (3.37 dB hump @ 5.80) | 12.41% | ⚠️ angle-dependent |
| Polarization | LHCP front (θ=0) / RHCP back (θ=180), bidirectional | LHCP, bidirectional | ✅ |
| S11 @ 2.45 / 5.8 GHz | −16.31 / −16.07 dB | ≤ −10 dB | ✅ |

## Angle dependence of AR (the one discrepancy)

The paper does not state the evaluation angle. Our AR at 5.8 GHz:

- θ = 0 (front broadside): 3.37 dB — hump splits the band into 3.85% + 4.93%
- θ = 180 (back broadside): 2.80 dB — **continuous 5.511–6.166 GHz (11.22%)**
- θ = 40°, φ = 90° (beam peak): 2.43 dB — band 5.708–6.050 (5.82%)

Evaluating AR on the back hemisphere (or taking the better of the two directions of the
bidirectional pattern) reproduces the paper's single continuous high-band AR window.
Combined best-of-both-hemispheres coverage: **5.511–6.187 GHz ≈ 11.4%**.

## Artifacts

- `results/dual_band_cp/s11.csv` — S11 vs freq (Discrete sweep)
- `results/dual_band_cp/ar_vs_freq.csv` — AR vs freq, θ=0, φ=0
- `results/dual_band_cp/ar_theta180.csv` — AR vs freq, θ=180, φ=0
- `results/dual_band_cp/ar_theta40_phi90.csv`, `ar_theta30_phi90.csv` — off-broadside cuts
- `results/dual_band_cp/gain_245.csv`, `gain_58.csv` — RHCP/LHCP theta cuts @ φ=0/90
- `scripts/` — build/run/extract/compare pipeline (see below)

## Pipeline

1. `Dual_Band_CP_run.py` (Ansoft folder) — build + adaptive solve + Discrete sweep + reports,
   wrapped by `cp_debug_run.py`, launched with:
   `ansysedt.exe -Logfile <log> -RunScriptAndExit cp_debug_run.py` (GUI mode; `-ng` cannot be
   combined with `-RunScriptAndExit` in AEDT 2022 R1)
2. `scripts/cp_extract.py` — pyaedt report export to CSV
3. `scripts/cp_compare.py` — authoritative S11/AR/gain parsing + paper comparison
4. `scripts/ar_theta.py`, `ar_extra_reports.py`, `ar_extra_compare.py` — AR angle study
   (`ar_shape.py` is a curve-inspection diagnostic)

## History

- Round 1: 6 passes (not converged), Fast sweep → AR off ~2 dB vs exact adaptive; SaveAs
  signature error lost the project at the last line.
- Round 2 (final): 10 passes, Discrete sweep → converged, zero warnings, all results above.
