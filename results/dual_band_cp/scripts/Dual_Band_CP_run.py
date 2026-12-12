# -*- coding: utf-8 -*-
"""
Rebuilds the HFSS project "Godfred1.aedt" from scratch:
  CPW-fed circularly polarised slot antenna, dual-band 2.45 / 5.8 GHz
  FR4 substrate 98 x 98 x 1 mm, PEC sheet top metal, airbox + radiation,
  wave port, multi-frequency adaptive setup, fast sweep 2-6.5 GHz,
  infinite sphere, and S11 / axial-ratio / CP-gain reports.

How to run (AEDT 2022 R1 or newer):
  Tools > Run Script...  -> pick this file.
Written for IronPython 2.7 (AEDT's built-in engine); also runs under the
CPython engine of newer AEDT versions.
"""

import ScriptEnv
ScriptEnv.Initialize("Ansoft.ElectronicsDesktop")
# oDesktop.RestoreWindow()   # disabled for batch (-ng) runs

# ---------------------------------------------------------------------------
# User options
# ---------------------------------------------------------------------------
DESIGN_NAME = "CPW_CP_Slot_Antenna"
ROTATE_LIKE_ORIGINAL = True   # apply the same two rotations as Godfred1.aedt
RUN_ANALYSIS = True          # True = solve immediately after building

# Design variables (name, value) - same values as the original file
VARIABLES = [
    ("G",  "98mm"),    # substrate / ground side length
    ("h",  "1mm"),     # substrate thickness
    ("Rr", "45.5mm"),  # circular slot radius
    ("L1", "42.5mm"),  # upper arm length
    ("L2", "45mm"),    # upper arm x-offset
    ("W1", "5mm"),     # upper strip width
    ("L3", "45.5mm"),  # feed line length
    ("L4", "36mm"),    # lower bar, right extension
    ("L5", "28mm"),    # lower bar, left extension
    ("d",  "5mm"),     # L-strip offset from feed
    ("L6", "33mm"),    # L-strip leg length
    ("L7", "27mm"),    # L-strip arm length
    ("gg", "0.8mm"),   # CPW gap
    ("L8", "20mm"),    # upper bar extra length
    ("L9", "13mm"),    # stub length
    ("Wf", "4mm"),     # CPW centre strip width
]

# ---------------------------------------------------------------------------
# Project / design
# ---------------------------------------------------------------------------
oProject = oDesktop.NewProject()
oProject.InsertDesign("HFSS", DESIGN_NAME, "DrivenModal", "")
oDesign = oProject.SetActiveDesign(DESIGN_NAME)
oEditor = oDesign.SetActiveEditor("3D Modeler")
oEditor.SetModelUnits(["NAME:Units Parameter", "Units:=", "mm", "Rescale:=", False])

new_props = ["NAME:NewProps"]
for name, val in VARIABLES:
    new_props.append(["NAME:" + name, "PropType:=", "VariableProp",
                      "UserDef:=", True, "Value:=", val])
oDesign.ChangeProperty(["NAME:AllTabs",
                        ["NAME:LocalVariableTab",
                         ["NAME:PropServers", "LocalVariables"],
                         new_props]])


def attrs(name, material="vacuum", color="(128 0 64)", transp=0.0, solve_inside=True):
    mat = '"%s"' % material if material else '""'
    return ["NAME:Attributes", "Name:=", name, "Flags:=", "", "Color:=", color,
            "Transparency:=", transp, "PartCoordinateSystem:=", "Global",
            "UDMId:=", "", "MaterialValue:=", mat, "SurfaceMaterialValue:=", '""',
            "SolveInside:=", solve_inside, "ShellElement:=", False,
            "ShellElementThickness:=", "0mm", "IsMaterialEditable:=", True,
            "UseMaterialAppearance:=", False, "IsLightweight:=", False]


def box(name, pos, size, material, color, transp):
    oEditor.CreateBox(["NAME:BoxParameters",
                       "XPosition:=", pos[0], "YPosition:=", pos[1], "ZPosition:=", pos[2],
                       "XSize:=", size[0], "YSize:=", size[1], "ZSize:=", size[2]],
                      attrs(name, material, color, transp))


def rect(name, x, y, z, w, hgt, axis="Z"):
    oEditor.CreateRectangle(["NAME:RectangleParameters", "IsCovered:=", True,
                             "XStart:=", x, "YStart:=", y, "ZStart:=", z,
                             "Width:=", w, "Height:=", hgt, "WhichAxis:=", axis],
                            attrs(name))


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
# Substrate
box("Substrate", ["0mm", "0mm", "0mm"], ["G", "G", "h"],
    "FR4_epoxy", "(143 175 143)", 0.6)

# Top metal (ground plane sheet on top of substrate)
rect("Top_metal", "0mm", "0mm", "h", "G", "G")

# Circular slot + CPW gaps, cut from the ground
oEditor.CreateCircle(["NAME:CircleParameters", "IsCovered:=", True,
                      "XCenter:=", "G/2", "YCenter:=", "G/2", "ZCenter:=", "h",
                      "Radius:=", "Rr", "WhichAxis:=", "Z", "NumSegments:=", "0"],
                     attrs("Slot"))
rect("Gap_L", "(G/2)-(Wf/2)-gg", "0mm", "h", "gg", "5mm")
rect("Gap_R", "G/2+Wf/2",        "0mm", "h", "gg", "5mm")

oEditor.Subtract(["NAME:Selections", "Blank Parts:=", "Top_metal",
                  "Tool Parts:=", "Slot,Gap_L,Gap_R"],
                 ["NAME:SubtractParameters", "KeepOriginals:=", False])

# Radiating strips inside the slot
rect("Feed",     "G/2-Wf/2",      "0mm",       "h", "Wf",            "L3")
rect("Lowerbar", "G/2-Wf/2-L5",   "L3",        "h", "L5+Wf+L4",      "Wf")
rect("Upperarm", "L2",            "G-L1",      "h", "W1",            "L1")
rect("Upperbar", "0mm",           "G-L1-W1",   "h", "L2+W1+L8+W1",   "W1")
rect("Stub",     "L2+W1+L8",      "G-L1-W1",   "h", "W1",            "L9")
rect("L_leg",    "G/2+Wf/2+d",    "0mm",       "h", "Wf",            "L6")
rect("L_arm",    "G/2+Wf/2+d",    "L6-Wf",     "h", "L7",            "Wf")

oEditor.Unite(["NAME:Selections",
               "Selections:=", "Top_metal,Feed,Lowerbar,Upperarm,Upperbar,Stub,L_leg,L_arm"],
              ["NAME:UniteParameters", "KeepOriginals:=", False])

# Airbox
box("Airbox", ["-31mm", "0mm", "-31mm"], ["160mm", "129mm", "63mm"],
    "vacuum", "(143 175 143)", 0.8)

# Wave port sheet (XZ plane at y = 0): x 40..58 mm, z -5..6 mm
rect("Port", "40mm", "0mm", "-5mm", "11mm", "18mm", axis="Y")

# ---------------------------------------------------------------------------
# Same orientation as the original file:
#   -90 deg about Z through the board centre, then -180 deg about global Z
# ---------------------------------------------------------------------------
ALL = "Substrate,Top_metal,Airbox,Port"
if ROTATE_LIKE_ORIGINAL:
    oEditor.CreateRelativeCS(["NAME:RelativeCSParameters", "Mode:=", "Axis/Position",
                              "OriginX:=", "G/2", "OriginY:=", "G/2", "OriginZ:=", "0mm",
                              "XAxisXvec:=", "1mm", "XAxisYvec:=", "0mm", "XAxisZvec:=", "0mm",
                              "YAxisXvec:=", "0mm", "YAxisYvec:=", "1mm", "YAxisZvec:=", "0mm"],
                             ["NAME:Attributes", "Name:=", "RelativeCS1"])
    oEditor.SetWCS(["NAME:SetWCS Parameter", "Working Coordinate System:=", "RelativeCS1",
                    "RegionDepCSOk:=", False])
    oEditor.Rotate(["NAME:Selections", "Selections:=", ALL, "NewPartsModelFlag:=", "Model"],
                   ["NAME:RotateParameters", "RotateAxis:=", "Z", "RotateAngle:=", "-90deg"])
    oEditor.SetWCS(["NAME:SetWCS Parameter", "Working Coordinate System:=", "Global",
                    "RegionDepCSOk:=", False])
    oEditor.Rotate(["NAME:Selections", "Selections:=", ALL, "NewPartsModelFlag:=", "Model"],
                   ["NAME:RotateParameters", "RotateAxis:=", "Z", "RotateAngle:=", "-180deg"])
    # integration line in rotated coordinates (centre of port, bottom->top edge)
    line_start = ["0mm", "-49mm", "6mm"]
    line_end   = ["0mm", "-49mm", "-5mm"]
else:
    line_start = ["49mm", "0mm", "6mm"]
    line_end   = ["49mm", "0mm", "-5mm"]

oEditor.FitAll()

# ---------------------------------------------------------------------------
# Boundaries and excitation
# ---------------------------------------------------------------------------
oBnd = oDesign.GetModule("BoundarySetup")
oBnd.AssignPerfectE(["NAME:PerfE1", "Objects:=", ["Top_metal"], "InfGroundPlane:=", False])
oBnd.AssignRadiation(["NAME:Rad1", "Objects:=", ["Airbox"],
                      "IsFssReference:=", False, "IsForPML:=", False])
oBnd.AssignWavePort(["NAME:1", "Objects:=", ["Port"], "NumModes:=", 1,
                     "RenormalizeAllTerminals:=", True, "UseLineModeAlignment:=", False,
                     "DoDeembed:=", False,
                     ["NAME:Modes",
                      ["NAME:Mode1", "ModeNum:=", 1, "UseIntLine:=", True,
                       ["NAME:IntLine", "Start:=", line_start, "End:=", line_end],
                       "AlignmentGroup:=", 0, "CharImp:=", "Zpi", "RenormImp:=", "50ohm"]],
                     "ShowReporterFilter:=", False, "ReporterFilter:=", [True],
                     "UseAnalyticAlignment:=", False])

# ---------------------------------------------------------------------------
# Solution setup: adapt at 2.45 and 5.8 GHz, fast sweep 2-6.5 GHz
# ---------------------------------------------------------------------------
oAna = oDesign.GetModule("AnalysisSetup")
oAna.InsertSetup("HfssDriven",
                 ["NAME:Setup1", "SolveType:=", "MultiFrequency",
                  ["NAME:MultipleAdaptiveFreqsSetup", "2.45GHz:=", [0.02], "5.8GHz:=", [0.02]],
                  "MaximumPasses:=", 10, "MinimumPasses:=", 1, "MinimumConvergedPasses:=", 1,
                  "PercentRefinement:=", 30, "IsEnabled:=", True,
                  ["NAME:MeshLink", "ImportMesh:=", False],
                  "BasisOrder:=", 1, "DoLambdaRefine:=", True, "DoMaterialLambda:=", True,
                  "SetLambdaTarget:=", False, "Target:=", 0.3333,
                  "UseMaxTetIncrease:=", False, "PortAccuracy:=", 2,
                  "UseABCOnPort:=", False, "SetPortMinMaxTri:=", False,
                  "DrivenSolverType:=", "Direct Solver",
                  "EnhancedLowFreqAccuracy:=", False, "SaveRadFieldsOnly:=", False,
                  "SaveAnyFields:=", True, "IESolverType:=", "Auto",
                  "LambdaTargetForIESolver:=", 0.15,
                  "UseDefaultLambdaTgtForIESolver:=", True,
                  "IE Solver Accuracy:=", "Balanced", "InfiniteSphereSetup:=", ""])
oAna.InsertFrequencySweep("Setup1",
                          ["NAME:Sweep", "IsEnabled:=", True, "RangeType:=", "LinearStep",
                           "RangeStart:=", "2GHz", "RangeEnd:=", "6.5GHz",
                           "RangeStep:=", "0.02GHz", "Type:=", "Discrete",
                           "SaveFields:=", True, "SaveRadFields:=", False,
                           "GenerateFieldsForAllFreqs:=", False])

# ---------------------------------------------------------------------------
# Far-field sphere
# ---------------------------------------------------------------------------
oRad = oDesign.GetModule("RadField")
oRad.InsertInfiniteSphereSetup(["NAME:Infinite Sphere1",
                                "UseCustomRadiationSurface:=", False,
                                "CSDefinition:=", "Theta-Phi", "Polarization:=", "Linear",
                                "ThetaStart:=", "0deg", "ThetaStop:=", "360deg",
                                "ThetaStep:=", "10deg",
                                "PhiStart:=", "-180deg", "PhiStop:=", "180deg",
                                "PhiStep:=", "10deg", "UseLocalCS:=", False])

# ---------------------------------------------------------------------------
# Validate, optionally solve, then create reports
# ---------------------------------------------------------------------------
oDesign.ValidateDesign()

# Save the build BEFORE solving (safety: keep geometry if solve fails)
oProject.SaveAs(r"C:\Users\Hulede\Documents\Ansoft\Dual_Band_CP_Antenna.aedt", True)

if RUN_ANALYSIS:
    oDesign.Analyze("Setup1")

oRep = oDesign.GetModule("ReportSetup")
try:
    oRep.CreateReport("S11", "Modal Solution Data", "Rectangular Plot", "Setup1 : Sweep",
                      ["Domain:=", "Sweep"], ["Freq:=", ["All"]],
                      ["X Component:=", "Freq", "Y Component:=", ["dB(S(1,1))"]])

    # Broadside axial ratio vs frequency
    oRep.CreateReport("Axial Ratio vs Freq", "Far Fields", "Rectangular Plot", "Setup1 : Sweep",
                      ["Context:=", "Infinite Sphere1"],
                      ["Theta:=", ["0deg"], "Phi:=", ["0deg"], "Freq:=", ["All"]],
                      ["X Component:=", "Freq", "Y Component:=", ["dB(AxialRatioValue)"]])

    # RHCP / LHCP gain patterns at both design frequencies
    for f in ["2.45GHz", "5.8GHz"]:
        oRep.CreateReport("CP Gain " + f, "Far Fields", "Radiation Pattern",
                          "Setup1 : LastAdaptive",
                          ["Context:=", "Infinite Sphere1"],
                          ["Theta:=", ["All"], "Phi:=", ["0deg", "90deg"], "Freq:=", [f]],
                          ["Ang Component:=", "Theta",
                           "Mag Component:=", ["dB(GainRHCP)", "dB(GainLHCP)"]])
except Exception as e:
    # Reports can only be drawn once results exist; re-run this block after solving.
    oDesktop.AddMessage(oProject.GetName(), DESIGN_NAME, 1,
                        "Reports not created yet (solve first): %s" % e)

oDesktop.AddMessage(oProject.GetName(), DESIGN_NAME, 0, "Godfred1 model built.")

# Project already saved above before the solve; persist results in place
oProject.Save()
oDesktop.AddMessage(oProject.GetName(), DESIGN_NAME, 0, "Project saved: Dual_Band_CP_Antenna.aedt")
