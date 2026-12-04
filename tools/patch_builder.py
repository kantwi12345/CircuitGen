import math
import os

import pythoncom
import win32com.client

from tools.antenna_calcs import patch_dimensions, patch_layout

# The ground plane extends slightly past the board edge so the port sheet
# is fully backed by ground (matches the validated original model).
GROUND_EXT_MM = 0.46

# HFSS material names per substrate (first one the solver accepts is used).
MATERIAL_CANDIDATES = {
    "FR4": ["FR4_epoxy"],
    "Rogers5880": [
        "rogers5880",
        "Rogers_5880",
        "Rogers RT/duroid 5880 (laminate)",
    ],
    "Rogers4350B": [
        "rogers4350b",
        "Rogers_4350B",
        "Rogers RO4350B (laminate)",
    ],
}


def _assign_material(editor, object_name, candidates):
    """Assign the first material name the solver accepts."""

    errors = []

    for material in candidates:
        try:
            editor.ChangeProperty(
                [
                    "NAME:AllTabs",
                    [
                        "NAME:Geometry3DAttributeTab",
                        [
                            "NAME:PropServers",
                            object_name
                        ],
                        [
                            "NAME:ChangedProps",
                            [
                                "NAME:Material",
                                "Value:=",
                                f"\"{material}\""
                            ]
                        ]
                    ]
                ]
            )
            return material, errors
        except Exception as exc:  # material name not in the library
            errors.append(f"{material}: {exc}")

    return None, errors


def _build_geometry(editor, layout, created=None):
    """Create the patch geometry with literal values."""

    created = created if created is not None else []

    substrate_x = f"{layout['board_x_mm']}mm"
    substrate_y = f"{layout['board_y_mm']}mm"
    substrate_h = f"{layout['thickness_mm']}mm"
    ground_y = f"-{GROUND_EXT_MM}mm"
    ground_h = f"{layout['board_y_mm'] + GROUND_EXT_MM}mm"
    patch_x = f"{layout['patch_x_mm']}mm"
    patch_y = f"{layout['patch_y_mm']}mm"
    patch_w = f"{layout['patch_width_mm']}mm"
    patch_l = f"{layout['patch_length_mm']}mm"
    feed_x = f"{layout['feed_x_mm']}mm"
    feed_w = f"{layout['feed_width_mm']}mm"
    port_x = f"{layout['port_x_mm']}mm"
    air = (
        f"{layout['air_x_mm']}mm",
        f"{layout['air_y_mm']}mm",
        f"{layout['air_z_mm']}mm",
        f"{layout['air_size_x_mm']}mm",
        f"{layout['air_size_y_mm']}mm",
        f"{layout['air_size_z_mm']}mm",
    )

    #
    # Substrate
    #
    editor.CreateBox(
        [
            "NAME:BoxParameters",
            "XPosition:=", "0mm",
            "YPosition:=", "0mm",
            "ZPosition:=", "0mm",
            "XSize:=", substrate_x,
            "YSize:=", substrate_y,
            "ZSize:=", substrate_h
        ],
        [
            "NAME:Attributes",
            "Name:=", "FR4_Substrate"
        ]
    )
    created.append("FR4_Substrate")

    #
    # Ground Plane
    #
    editor.CreateRectangle(
        [
            "NAME:RectangleParameters",
            "IsCovered:=", True,
            "XStart:=", "0mm",
            "YStart:=", ground_y,
            "ZStart:=", "0mm",
            "Width:=", substrate_x,
            "Height:=", ground_h,
            "WhichAxis:=", "Z"
        ],
        [
            "NAME:Attributes",
            "Name:=", "GroundPlane"
        ]
    )

    #
    # Patch
    #
    editor.CreateRectangle(
        [
            "NAME:RectangleParameters",
            "IsCovered:=", True,
            "XStart:=", patch_x,
            "YStart:=", patch_y,
            "ZStart:=", substrate_h,
            "Width:=", patch_w,
            "Height:=", patch_l,
            "WhichAxis:=", "Z"
        ],
        [
            "NAME:Attributes",
            "Name:=", "Patch"
        ]
    )

    #
    # Feed Line - 50 ohm line from the board edge, extending into the
    # patch when an inset tap is used (feed_rect_length_mm = gap + inset).
    #
    editor.CreateRectangle(
        [
            "NAME:RectangleParameters",
            "IsCovered:=", True,
            "XStart:=", feed_x,
            "YStart:=", "0mm",
            "ZStart:=", substrate_h,
            "Width:=", feed_w,
            "Height:=", f"{layout['feed_rect_length_mm']}mm",
            "WhichAxis:=", "Z"
        ],
        [
            "NAME:Attributes",
            "Name:=", "FeedLine"
        ]
    )

    # Inset tap: cut a window out of the patch around the feed line so the
    # line only joins the patch metal at the inset depth. The two side
    # strips of the window become the notch gaps.
    if layout.get("feed_inset_mm", 0.0) > 0:
        notch_w = layout["notch_width_mm"]
        editor.CreateRectangle(
            [
                "NAME:RectangleParameters",
                "IsCovered:=", True,
                "XStart:=", f"{layout['feed_x_mm'] - notch_w}mm",
                "YStart:=", f"{layout['patch_y_mm']}mm",
                "ZStart:=", substrate_h,
                "Width:=", f"{layout['feed_width_mm'] + 2.0 * notch_w}mm",
                "Height:=", f"{layout['feed_inset_mm']}mm",
                "WhichAxis:=", "Z"
            ],
            [
                "NAME:Attributes",
                "Name:=", "InsetCut"
            ]
        )
        editor.Subtract(
            [
                "NAME:Selections",
                "Blank Parts:=", "Patch",
                "Tool Parts:=", "InsetCut",
            ],
            ["NAME:SubtractParameters", "KeepOriginals:=", False],
        )

    #
    # Port Sheet - on the board edge, under the feed line
    #
    editor.CreateRectangle(
        [
            "NAME:RectangleParameters",
            "IsCovered:=", True,
            "XStart:=", port_x,
            "YStart:=", "0mm",
            "ZStart:=", "0mm",
            "Width:=", substrate_h,
            "Height:=", feed_w,
            "WhichAxis:=", "Y"
        ],
        [
            "NAME:Attributes",
            "Name:=", "PortSheet"
        ]
    )

    #
    # Air Box
    #
    editor.CreateBox(
        [
            "NAME:BoxParameters",
            "XPosition:=", air[0],
            "YPosition:=", air[1],
            "ZPosition:=", air[2],
            "XSize:=", air[3],
            "YSize:=", air[4],
            "ZSize:=", air[5]
        ],
        [
            "NAME:Attributes",
            "Name:=", "AirBox"
        ]
    )


def create_patch_antenna(
    width_mm=None,
    length_mm=None,
    frequency_ghz=2.4,
    thickness_mm=1.6,
    er=4.4,
    substrate="FR4",
    inset_mm=0.0,
):

    """
    Build the microstrip patch antenna.

    Every dimension is derived from the operating frequency and substrate so
    the geometry is self-consistent at any frequency. ``inset_mm`` sets the
    inset-feed tap depth (0 = plain edge feed).
    """

    pythoncom.CoInitialize()

    try:

        layout = patch_layout(
            frequency_ghz,
            er=er,
            h_mm=thickness_mm,
            width_mm=width_mm,
            length_mm=length_mm,
            inset_mm=inset_mm,
        )

        if layout["checks"]:
            raise ValueError(
                "inconsistent patch layout: " + "; ".join(layout["checks"])
            )

        app = win32com.client.Dispatch(
            "Ansoft.ElectronicsDesktop"
        )

        desktop = app.GetAppDesktop()

        project = desktop.NewProject()

        project_name = project.GetName()

        project.InsertDesign(
            "HFSS",
            "PatchAntenna",
            "DrivenModal",
            ""
        )

        design = project.SetActiveDesign(
            "PatchAntenna"
        )

        editor = design.SetActiveEditor(
            "3D Modeler"
        )

        #
        # Geometry - literal values.
        #
        _build_geometry(editor, layout, [])

        #
        # Assign substrate material
        #
        candidates = MATERIAL_CANDIDATES.get(
            substrate, ["FR4_epoxy"]
        )
        material, material_errors = _assign_material(
            editor, "FR4_Substrate", candidates
        )

        if material is None:
            material = "FR4_epoxy"
            _assign_material(editor, "FR4_Substrate", [material])

        #
        # Boundary Setup
        #
        boundary_module = design.GetModule(
            "BoundarySetup"
        )

        boundary_module.AssignPerfectE(
            [
                "NAME:PerfE1",
                "Objects:=",
                ["GroundPlane"],
                "InfGroundPlane:=",
                False
            ]
        )

        # The feed line and patch are conductors too. Without a conductor
        # boundary on them HFSS does not recognise them as a conductor
        # touching the lumped port, which triggers
        # "Lumped Port Warning: only 1 conductor touches the port".
        boundary_module.AssignPerfectE(
            [
                "NAME:PerfE2",
                "Objects:=",
                ["Patch", "FeedLine"],
                "InfGroundPlane:=",
                False
            ]
        )

        boundary_module.AssignRadiation(
            [
                "NAME:Rad1",
                "Objects:=",
                ["AirBox"]
            ]
        )

        return {
            "status": "Patch antenna ready for simulation",
            "frequency_ghz": frequency_ghz,
            "substrate": substrate,
            "material": material,
            "patch_width_mm": layout["patch_width_mm"],
            "patch_length_mm": layout["patch_length_mm"],
            "feed_width_mm": layout["feed_width_mm"],
            "feed_length_mm": layout["feed_length_mm"],
            "feed_inset_mm": layout["feed_inset_mm"],
            "notch_width_mm": layout["notch_width_mm"],
            "board_x_mm": layout["board_x_mm"],
            "board_y_mm": layout["board_y_mm"],
            "lambda0_mm": layout["lambda0_mm"],
            "objects": [
                "FR4_Substrate",
                "GroundPlane",
                "Patch",
                "FeedLine",
                "PortSheet",
                "AirBox"
            ],
            "boundaries": [
                "PerfE1",
                "PerfE2",
                "Rad1"
            ],
        }

    finally:
        pythoncom.CoUninitialize()
