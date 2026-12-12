# -*- coding: utf-8 -*-
"""Create + export extra AR-vs-freq reports (no re-solve):
  AR Theta180      : back broadside (theta=180, phi=0)
  AR Theta40 Phi90 : 5.8 GHz beam-peak-ish angle (theta=40, phi=90)
  AR Theta30 Phi90 : another candidate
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

try:
    from ansys.aedt.core import Hfss
except ImportError:
    from pyaedt import Hfss

hfss = Hfss(project=PROJECT, design=DESIGN, non_graphical=True, new_desktop=True)
try:
    rep = hfss.oreportsetup
    wanted = [
        ("AR Theta180", "theta180", "180deg", "0deg"),
        ("AR Theta40 Phi90", "theta40_phi90", "40deg", "90deg"),
        ("AR Theta30 Phi90", "theta30_phi90", "30deg", "90deg"),
    ]
    for name, tag, th, phi in wanted:
        try:
            rep.CreateReport(name, "Far Fields", "Rectangular Plot", "Setup1 : Sweep",
                             ["Context:=", "Infinite Sphere1"],
                             ["Theta:=", [th], "Phi:=", [phi], "Freq:=", ["All"]],
                             ["X Component:=", "Freq",
                              "Y Component:=", ["dB(AxialRatioValue)"]])
            print("created:", name)
        except Exception as e:
            print("create failed for %s: %s" % (name, e))
        path = os.path.join(OUTDIR, "ar_%s.csv" % tag)
        try:
            rep.ExportToFile(name, path)
            print("exported:", name, "->", path)
        except Exception as e:
            print("export failed for %s: %s" % (name, e))
finally:
    try:
        hfss.release_desktop()
    except Exception:
        pass
print("DONE")
