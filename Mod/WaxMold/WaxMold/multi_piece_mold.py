"""Multi-piece main mold-body generation from multiple user-defined planar parting planes.

This implementation partitions supported mold stock with planar half-spaces.
It does not claim to solve curved parting surfaces or automatically optimize
parting topology. CAD document creation is transactional: failed object creation
removes every partial result and leaves the source pattern untouched.
"""
import FreeCAD as App
import Part
import math

MAX_PARTING_PLANES = 200
MAX_MOLD_PIECES = 200

from .pull_direction import normalized


def _copy_transform(shape, placement):
    result = shape.copy()
    result.transformShape(placement.toMatrix(), True)
    return result


def _plane_halfspaces(point, normal, extent):
    """Return large positive/negative half-space solids for a plane."""
    axis = normalized(normal)
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    size = max(float(extent) * 4.0, 100.0)
    depth = max(float(extent) * 2.0, 100.0)
    positive_local = Part.makeBox(
        size, size, depth,
        App.Vector(-size * 0.5, -size * 0.5, 0.0))
    negative_local = Part.makeBox(
        size, size, depth,
        App.Vector(-size * 0.5, -size * 0.5, -depth))
    placement = App.Placement(point, rotation)
    return (_copy_transform(positive_local, placement),
            _copy_transform(negative_local, placement))


def _shape_solids(shape):
    if shape.isNull():
        return []
    if shape.ShapeType == "Solid":
        return [shape]
    return list(shape.Solids)


def _valid_plane_object(plane, pattern_obj):
    required = ("PlanePoint", "PullDirection", "SourcePattern")
    if any(not hasattr(plane, name) for name in required):
        raise ValueError("Every selected split object must be a WaxMold parting-plane proposal.")
    if plane.SourcePattern != pattern_obj:
        raise ValueError("All selected parting planes must belong to the selected pattern.")
    if plane.Shape.isNull() or not plane.Shape.isValid():
        raise ValueError("A selected parting-plane proposal has invalid geometry.")
    return App.Vector(plane.PlanePoint), normalized(plane.PullDirection)


def _make_stock_local(stock_type, bounds, polygon_sides=6, custom_stock=None):
    """Create rectangular, cylindrical, regular-polygon or supplied stock."""
    x0, x1, y0, y1, z0, z1 = bounds
    height = z1 - z0
    kind = str(stock_type).strip().lower()
    if kind == "rectangular":
        return Part.makeBox(x1 - x0, y1 - y0, height,
                            App.Vector(x0, y0, z0))
    if kind == "cylindrical":
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        radius = 0.5 * math.hypot(x1 - x0, y1 - y0)
        return Part.makeCylinder(radius, height, App.Vector(cx, cy, z0))
    if kind == "polygonal":
        sides = int(polygon_sides)
        if sides < 3:
            raise ValueError("A polygonal mold stock requires at least three sides.")
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        # Enlarge the circumradius so every expanded rectangle corner
        # remains inside the polygon for any angular phase.
        radius = (0.5 * math.hypot(x1 - x0, y1 - y0) /
                  math.cos(math.pi / sides))
        points = [
            App.Vector(cx + radius * math.cos(2.0 * math.pi * i / sides),
                       cy + radius * math.sin(2.0 * math.pi * i / sides), z0)
            for i in range(sides)
        ]
        face = Part.Face(Part.makePolygon(points + [points[0]]))
        return face.extrude(App.Vector(0, 0, height))
    if kind == "custom":
        if custom_stock is None or not hasattr(custom_stock, "Shape"):
            raise ValueError("Select a valid custom stock solid.")
        shape = custom_stock.Shape
        if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
            raise ValueError("Custom stock must be one valid solid.")
        return shape.copy()
    raise ValueError("Unsupported mold stock type: {}".format(stock_type))


def _orient_stock_to_world(stock_local, stock_type, rotation):
    """Place generated local stock in world coordinates without moving custom stock.

    Custom stock is selected as an already-positioned world-space CAD solid.
    Generated stock is built in the pull-aligned local frame and must be rotated
    back into the world frame.
    """
    if str(stock_type).strip().lower() == "custom":
        return stock_local.copy()
    return _copy_transform(
        stock_local, App.Placement(App.Vector(0, 0, 0), rotation))


def create_multi_piece_mold_body(doc, pattern_obj, parting_plane_objects,
                                 pull_direction=(0, 0, 1), margin=20.0,
                                 plate_extra=20.0, minimum_piece_volume=1e-5,
                                 stock_type="rectangular", polygon_sides=6,
                                 custom_stock=None):
    """Partition stock by N planes, then cut each cell by its pattern portion.

    The implementation enforces explicit 200-plane and 200-piece safety limits.
    Actual useful piece count remains dependent on geometry-kernel robustness.
    """
    if pattern_obj is None or not hasattr(pattern_obj, "Shape"):
        raise ValueError("A pattern object with a Part Shape is required.")
    pattern = pattern_obj.Shape
    if pattern.isNull() or not pattern.isValid() or len(pattern.Solids) != 1:
        raise ValueError("The selected pattern must be one valid solid.")
    planes = list(parting_plane_objects or [])
    if not planes:
        raise ValueError("Select at least one parting-plane proposal.")
    if len(planes) > MAX_PARTING_PLANES:
        raise ValueError("At most {} parting locations are supported in one mold build.".format(MAX_PARTING_PLANES))
    margin, plate_extra = float(margin), float(plate_extra)
    minimum_piece_volume = float(minimum_piece_volume)
    if not all(math.isfinite(value) for value in
               (margin, plate_extra, minimum_piece_volume)):
        raise ValueError("Stock dimensions and minimum piece volume must be finite.")
    if margin <= 0 or plate_extra <= 0:
        raise ValueError("Stock margin and extra thickness must be greater than zero.")
    if minimum_piece_volume < 0:
        raise ValueError("Minimum piece volume cannot be negative.")

    axis = normalized(pull_direction)
    rotation = App.Rotation(App.Vector(0, 0, 1), axis)
    local_pattern = _copy_transform(pattern, App.Placement(App.Vector(0, 0, 0), rotation.inverted()))
    bb = local_pattern.BoundBox
    if min(bb.XLength, bb.YLength, bb.ZLength) <= 1e-8:
        raise ValueError("Pattern has a degenerate bounding box.")

    x0, x1 = bb.XMin - margin, bb.XMax + margin
    y0, y1 = bb.YMin - margin, bb.YMax + margin
    z0, z1 = bb.ZMin - plate_extra, bb.ZMax + plate_extra
    stock_local = _make_stock_local(
        stock_type, (x0, x1, y0, y1, z0, z1),
        polygon_sides=polygon_sides, custom_stock=custom_stock)
    stock = _orient_stock_to_world(stock_local, stock_type, rotation)
    if stock.isNull() or not stock.isValid() or len(stock.Solids) != 1:
        raise ValueError("The final mold stock must be one valid solid.")
    extent = max(stock.BoundBox.DiagonalLength, 10.0)

    validated = [_valid_plane_object(item, pattern_obj) for item in planes]
    pattern_in_stock = stock.common(pattern)
    if pattern_in_stock.isNull() or abs(float(pattern_in_stock.Volume) - float(pattern.Volume)) > max(1e-5, float(pattern.Volume) * 1e-7):
        raise RuntimeError("Generated stock does not fully contain the selected pattern.")
    cells = [stock]
    split_count = 0
    for index, (point, normal) in enumerate(validated, 1):
        positive, negative = _plane_halfspaces(point, normal, extent)
        next_cells = []
        for cell in cells:
            try:
                side_a = cell.common(positive)
                side_b = cell.common(negative)
            except Exception as exc:
                raise RuntimeError("Boolean partition failed at split plane {}: {}".format(index, exc))
            pieces_a = [s for s in _shape_solids(side_a) if s.Volume > minimum_piece_volume]
            pieces_b = [s for s in _shape_solids(side_b) if s.Volume > minimum_piece_volume]
            candidates = pieces_a + pieces_b
            if len(candidates) >= 2:
                split_count += 1
            elif len(candidates) == 1:
                # Plane did not divide this cell; preserve the unsplit result.
                pass
            next_cells.extend(candidates)
        if not next_cells:
            raise RuntimeError("The selected split planes removed all stock; check plane positions.")
        if len(next_cells) > MAX_MOLD_PIECES:
            raise RuntimeError("The split plan would create {} pieces, exceeding the supported limit of {}.".format(len(next_cells), MAX_MOLD_PIECES))
        cells = next_cells

    partition_volume = sum(float(cell.Volume) for cell in cells)
    stock_volume = float(stock.Volume)
    partition_tolerance = max(1e-5, stock_volume * 1e-7)
    if abs(partition_volume - stock_volume) > partition_tolerance:
        raise RuntimeError("The split planes did not conserve stock volume; review plane geometry.")

    for i, first in enumerate(cells):
        for second in cells[i + 1:]:
            overlap = first.common(second)
            if not overlap.isNull() and float(overlap.Volume) > partition_tolerance:
                raise RuntimeError("Two generated stock regions overlap volumetrically.")

    output_shapes = []
    for index, cell in enumerate(cells, 1):
        try:
            cavity_region = cell.common(pattern)
            if cavity_region.isNull() or cavity_region.Volume <= minimum_piece_volume:
                cavity_region = None
            body = cell.cut(cavity_region) if cavity_region is not None else cell
        except Exception as exc:
            raise RuntimeError("Cavity cut failed for mold-body region {}: {}".format(index, exc))
        if body.isNull() or not body.isValid():
            raise RuntimeError("Generated mold-body region {} is invalid.".format(index))
        solids = _shape_solids(body)
        if len(solids) != 1:
            raise RuntimeError(
                "Mold-body region {} became {} disconnected solids. "
                "Revise the split layout instead of silently treating them as one piece."
                .format(index, len(solids)))
        output_shapes.append(solids[0])

    # Reject duplicate/overlapping cells and verify the partition conserves stock.
    total_volume = sum(float(s.Volume) for s in output_shapes)
    expected_body_volume = stock_volume - float(pattern.Volume)
    body_tolerance = max(1e-5, stock_volume * 1e-7)
    if abs(total_volume - expected_body_volume) > body_tolerance:
        raise RuntimeError("Mold-body volume does not match stock minus pattern volume.")
    if total_volume <= 0:
        raise RuntimeError("No usable mold-body volume was generated.")
    created_objects = []
    try:
        group = doc.addObject("App::DocumentObjectGroup", "WaxMoldMultiPieceBody")
        created_objects.append(group)
        group.Label = "WaxMold — Multi-piece main mold body"
        group.addProperty("App::PropertyLink", "SourcePattern", "WaxMold")
        group.SourcePattern = pattern_obj
        group.addProperty("App::PropertyLinkList", "PartingPlanes", "WaxMold")
        group.PartingPlanes = planes
        group.addProperty("App::PropertyVector", "PullDirection", "WaxMold")
        group.PullDirection = axis
        group.addProperty("App::PropertyLength", "StockMargin", "WaxMold")
        group.StockMargin = margin
        group.addProperty("App::PropertyEnumeration", "StockType", "WaxMold")
        group.StockType = ["Rectangular", "Cylindrical", "Polygonal", "Custom"]
        group.StockType = {"rectangular": "Rectangular", "cylindrical": "Cylindrical",
                           "polygonal": "Polygonal", "custom": "Custom"}[
                               str(stock_type).strip().lower()]
        group.addProperty("App::PropertyInteger", "PolygonSideCount", "WaxMold")
        group.PolygonSideCount = int(polygon_sides)
        if custom_stock is not None:
            group.addProperty("App::PropertyLink", "CustomStockSource", "WaxMold")
            group.CustomStockSource = custom_stock
        group.addProperty("App::PropertyLength", "ExtraThickness", "WaxMold")
        group.ExtraThickness = plate_extra
        group.addProperty("App::PropertyInteger", "PartingPlaneCount", "WaxMold")
        group.PartingPlaneCount = len(planes)
        group.addProperty("App::PropertyInteger", "GeneratedBodyPieceCount", "WaxMold")
        group.GeneratedBodyPieceCount = len(output_shapes)
        group.addProperty("App::PropertyInteger", "EffectiveStockSplitCount", "WaxMold")
        group.EffectiveStockSplitCount = split_count
        group.addProperty("App::PropertyLength", "StockBoundingBoxX", "WaxMold")
        group.StockBoundingBoxX = stock.BoundBox.XLength
        group.addProperty("App::PropertyLength", "StockBoundingBoxY", "WaxMold")
        group.StockBoundingBoxY = stock.BoundBox.YLength
        group.addProperty("App::PropertyLength", "StockBoundingBoxZ", "WaxMold")
        group.StockBoundingBoxZ = stock.BoundBox.ZLength
        group.addProperty("App::PropertyVolume", "StockVolume", "WaxMold")
        group.StockVolume = stock_volume
        group.addProperty("App::PropertyVolume", "GeneratedBodyVolume", "WaxMold")
        group.GeneratedBodyVolume = total_volume
        group.addProperty("App::PropertyString", "GenerationStatus", "WaxMold")
        group.GenerationStatus = (
            "Planar multi-piece {} stock; stock is one valid solid and volume is conserved. "
            "Inspect every interface, cavity, clearance and opening path before manufacture."
            .format(str(stock_type).lower()))
    
        for index, shape in enumerate(output_shapes, 1):
            obj = doc.addObject("Part::Feature", "WaxMoldBodyPiece{:03d}".format(index))
            created_objects.append(obj)
            obj.Label = "Main mold body piece {:03d}".format(index)
            obj.Shape = shape
            obj.addProperty("App::PropertyInteger", "BodyPieceIndex", "WaxMold")
            obj.BodyPieceIndex = index
            obj.ViewObject.ShapeColor = (0.78, 0.82, 0.88)
            group.addObject(obj)
    
        doc.recompute()
        return group, output_shapes
    except Exception:
        for created in reversed(created_objects):
            try:
                doc.removeObject(created.Name)
            except Exception:
                pass
        try:
            doc.recompute()
        except Exception:
            pass
        raise
