"""Read-only geometric analysis for selected FreeCAD shapes."""
import FreeCAD as App


def analyze_shape(shape):
    if shape is None or shape.isNull():
        raise ValueError("Selected object has no usable Shape.")

    bb = shape.BoundBox
    center = bb.Center
    return {
        "is_null": shape.isNull(),
        "is_valid": shape.isValid(),
        "solids": len(shape.Solids),
        "shells": len(shape.Shells),
        "faces": len(shape.Faces),
        "edges": len(shape.Edges),
        "vertices": len(shape.Vertexes),
        "volume": float(shape.Volume),
        "area": float(shape.Area),
        "bbox": {
            "xmin": bb.XMin, "xmax": bb.XMax,
            "ymin": bb.YMin, "ymax": bb.YMax,
            "zmin": bb.ZMin, "zmax": bb.ZMax,
            "xlen": bb.XLength, "ylen": bb.YLength, "zlen": bb.ZLength,
        },
        "center": (center.x, center.y, center.z),
    }


def format_report(name, data):
    b = data["bbox"]
    c = data["center"]
    lines = [
        "WaxMold — Pattern analysis",
        "Object: {}".format(name),
        "Valid B-rep: {}".format("Yes" if data["is_valid"] else "NO"),
        "Solids: {} | Shells: {}".format(data["solids"], data["shells"]),
        "Faces: {} | Edges: {} | Vertices: {}".format(
            data["faces"], data["edges"], data["vertices"]),
        "Volume: {:.3f} mm³".format(data["volume"]),
        "Surface area: {:.3f} mm²".format(data["area"]),
        "Bounding box (mm): {:.3f} × {:.3f} × {:.3f}".format(
            b["xlen"], b["ylen"], b["zlen"]),
        "Center (mm): ({:.3f}, {:.3f}, {:.3f})".format(*c),
    ]
    return "\n".join(lines)
