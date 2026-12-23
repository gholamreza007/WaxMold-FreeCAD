"""Configurable injection-wax mold plate stack and tooling layout.

All dimensions are user-supplied in millimetres. This module does not embed
vendor standards, screw standards, fit classes or process recommendations.
The CAD adapter creates geometric envelopes/holes only; threads, strength,
thermal adequacy and certified fit remain outside this geometry contract.
"""
import json
import math

_PLATE_ROLES = {
    "cavity", "core", "support", "backing", "clamp", "ejector",
    "ejector_retainer", "spacer", "manifold", "custom"
}


def _positive(value, label, allow_zero=False):
    value = float(value)
    if not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
        raise ValueError("{} must be finite and {}.".format(label, "nonnegative" if allow_zero else "positive"))
    return value


def _point3(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("{} must contain three coordinates.".format(label))
    point = tuple(float(v) for v in value)
    if not all(math.isfinite(v) for v in point):
        raise ValueError("{} coordinates must be finite.".format(label))
    return point


def validate_mold_tooling_spec(spec):
    """Validate a complete explicit plate/hardware/cooling configuration."""
    if not isinstance(spec, dict) or spec.get("schema_version") != 1:
        raise ValueError("Mold tooling schema_version must be 1.")
    if str(spec.get("units", "")).lower() != "mm":
        raise ValueError("Mold tooling currently requires explicit millimetre units.")
    plates = spec.get("plates")
    if not isinstance(plates, list) or not plates:
        raise ValueError("At least one mold plate is required.")
    plate_map = {}
    for index, plate in enumerate(plates):
        pid = str(plate.get("id", "")).strip()
        if not pid or pid in plate_map:
            raise ValueError("Plate IDs must be nonempty and unique.")
        role = str(plate.get("role", "custom")).lower()
        if role not in _PLATE_ROLES:
            raise ValueError("Unsupported plate role: {}".format(role))
        record = dict(plate)
        record["id"] = pid
        record["role"] = role
        record["width"] = _positive(plate.get("width"), pid + ".width")
        record["length"] = _positive(plate.get("length"), pid + ".length")
        record["thickness"] = _positive(plate.get("thickness"), pid + ".thickness")
        record["x"] = float(plate.get("x", 0.0))
        record["y"] = float(plate.get("y", 0.0))
        record["z"] = float(plate.get("z"))
        if not all(math.isfinite(record[k]) for k in ("x", "y", "z")):
            raise ValueError("Plate {} placement must be finite.".format(pid))
        record["minimum_web"] = _positive(plate.get("minimum_web", 0.0), pid + ".minimum_web", True)
        plate_map[pid] = record
    ordered = sorted(plate_map.values(), key=lambda p: (p["z"], p["id"]))
    for index, first in enumerate(ordered):
        for second in ordered[index + 1:]:
            z_overlap = min(first["z"] + first["thickness"], second["z"] + second["thickness"]) - max(first["z"], second["z"])
            xy_overlap = (abs(first["x"]-second["x"]) * 2 < first["width"]+second["width"] and
                          abs(first["y"]-second["y"]) * 2 < first["length"]+second["length"])
            if z_overlap > 1e-7 and xy_overlap:
                raise ValueError("Plate solids {} and {} overlap in volume.".format(first["id"], second["id"]))
    def hosts(value, label):
        if not isinstance(value, list) or not value:
            raise ValueError("{} must name one or more host plate IDs.".format(label))
        result = [str(x) for x in value]
        if len(set(result)) != len(result) or any(x not in plate_map for x in result):
            raise ValueError("{} contains duplicate or unknown plate IDs.".format(label))
        return result
    guides = spec.get("guides", [])
    guide_points = []
    for i, guide in enumerate(guides):
        name = str(guide.get("id", "guide_{}".format(i+1)))
        x, y = _point3([guide.get("x"), guide.get("y"), 0], name + ".position")[:2]
        pin_d = _positive(guide.get("pin_diameter"), name + ".pin_diameter")
        hole_d = _positive(guide.get("pin_hole_diameter"), name + ".pin_hole_diameter")
        bush_od = _positive(guide.get("bushing_outer_diameter"), name + ".bushing_outer_diameter")
        bush_id = _positive(guide.get("bushing_bore_diameter"), name + ".bushing_bore_diameter")
        bush_hole = _positive(guide.get("bushing_seat_diameter"), name + ".bushing_seat_diameter")
        if hole_d < pin_d or bush_id <= pin_d or bush_hole < bush_od or bush_od <= bush_id:
            raise ValueError("Guide {} has incompatible explicit pin/bore/seat diameters.".format(name))
        pin_hosts = hosts(guide.get("pin_hole_plate_ids"), name + ".pin_hole_plate_ids")
        bush_hosts = hosts(guide.get("bushing_plate_ids"), name + ".bushing_plate_ids")
        pin_z = float(guide.get("pin_z"))
        pin_len = _positive(guide.get("pin_length"), name + ".pin_length")
        bush_z = float(guide.get("bushing_z"))
        bush_len = _positive(guide.get("bushing_length"), name + ".bushing_length")
        if not all(math.isfinite(v) for v in (pin_z, bush_z)):
            raise ValueError("Guide {} axial placements must be finite.".format(name))
        for pid in pin_hosts:
            p = plate_map[pid]
            if not (p["x"]-p["width"]/2+hole_d/2 <= x <= p["x"]+p["width"]/2-hole_d/2 and p["y"]-p["length"]/2+hole_d/2 <= y <= p["y"]+p["length"]/2-hole_d/2):
                raise ValueError("Guide {} pin bore falls outside plate {}.".format(name, pid))
        for pid in bush_hosts:
            p = plate_map[pid]
            if not (p["x"]-p["width"]/2+bush_hole/2 <= x <= p["x"]+p["width"]/2-bush_hole/2 and p["y"]-p["length"]/2+bush_hole/2 <= y <= p["y"]+p["length"]/2-bush_hole/2):
                raise ValueError("Guide {} bushing seat falls outside plate {}.".format(name, pid))
        guide_points.append({"id": name, "x": x, "y": y, "pin_d": pin_d, "hole_d": hole_d, "bush_od": bush_od, "bush_id": bush_id, "bush_hole": bush_hole, "pin_hosts": pin_hosts, "bush_hosts": bush_hosts, "pin_z": pin_z, "pin_length": pin_len, "bush_z": bush_z, "bush_length": bush_len})
    fasteners = []
    for i, item in enumerate(spec.get("fasteners", [])):
        name = str(item.get("id", "fastener_{}".format(i+1)))
        x = float(item.get("x")); y = float(item.get("y"))
        shaft = _positive(item.get("shaft_diameter"), name + ".shaft_diameter")
        clearance = _positive(item.get("clearance_hole_diameter"), name + ".clearance_hole_diameter")
        head = _positive(item.get("head_diameter"), name + ".head_diameter")
        head_h = _positive(item.get("head_height"), name + ".head_height")
        length = _positive(item.get("length"), name + ".length")
        if not all(math.isfinite(v) for v in (x, y)) or clearance < shaft or head < shaft:
            raise ValueError("Fastener {} has invalid placement or diameter hierarchy.".format(name))
        host_ids = hosts(item.get("host_plate_ids"), name + ".host_plate_ids")
        for pid in host_ids:
            p = plate_map[pid]
            if not (p["x"]-p["width"]/2+clearance/2 <= x <= p["x"]+p["width"]/2-clearance/2 and p["y"]-p["length"]/2+clearance/2 <= y <= p["y"]+p["length"]/2-clearance/2):
                raise ValueError("Fastener {} hole falls outside plate {}.".format(name, pid))
        fasteners.append({"id": name, "x": x, "y": y, "shaft_d": shaft, "clearance_d": clearance, "head_d": head, "head_h": head_h, "length": length, "host_ids": host_ids, "z": float(item.get("z", 0.0))})
    ejectors = []
    for i, item in enumerate(spec.get("ejectors", [])):
        name = str(item.get("id", "ejector_{}".format(i+1)))
        x = float(item.get("x")); y = float(item.get("y"))
        diameter = _positive(item.get("diameter"), name + ".diameter")
        hole = _positive(item.get("hole_diameter"), name + ".hole_diameter")
        z0 = float(item.get("z_start")); z1 = float(item.get("z_end"))
        if not all(math.isfinite(v) for v in (x, y, z0, z1)) or z1 <= z0 or hole < diameter:
            raise ValueError("Ejector {} has invalid dimensions or axial extent.".format(name))
        host_ids = hosts(item.get("host_plate_ids"), name + ".host_plate_ids")
        for pid in host_ids:
            p = plate_map[pid]
            if not (p["x"]-p["width"]/2+hole/2 <= x <= p["x"]+p["width"]/2-hole/2 and p["y"]-p["length"]/2+hole/2 <= y <= p["y"]+p["length"]/2-hole/2):
                raise ValueError("Ejector {} bore falls outside plate {}.".format(name, pid))
        ejectors.append({"id": name, "x": x, "y": y, "diameter": diameter, "hole": hole, "z0": z0, "z1": z1, "host_ids": host_ids})
    cooling = []
    for i, circuit in enumerate(spec.get("cooling", [])):
        name = str(circuit.get("id", "cooling_{}".format(i+1)))
        pid = str(circuit.get("plate_id", ""))
        if pid not in plate_map:
            raise ValueError("Cooling circuit {} references an unknown plate.".format(name))
        diameter = _positive(circuit.get("diameter"), name + ".diameter")
        points = circuit.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("Cooling circuit {} requires at least two route points.".format(name))
        route = [_point3(point, name + ".point") for point in points]
        plate = plate_map[pid]
        for point in route:
            x, y, z = point
            if not (plate["x"]-plate["width"]/2+diameter/2 <= x <= plate["x"]+plate["width"]/2-diameter/2 and
                    plate["y"]-plate["length"]/2+diameter/2 <= y <= plate["y"]+plate["length"]/2-diameter/2 and
                    plate["z"]+diameter/2 <= z <= plate["z"]+plate["thickness"]-diameter/2):
                raise ValueError("Cooling route {} leaves the safe interior envelope of plate {}.".format(name, pid))
        cooling.append({"id": name, "plate_id": pid, "diameter": diameter, "points": route})
    # Keep a canonical, serializable configuration for document persistence.
    normalized = {"schema_version": 1, "units": "mm", "plates": list(plate_map.values()),
                  "guides": guide_points, "fasteners": fasteners, "ejectors": ejectors, "cooling": cooling}
    return normalized


def parse_mold_tooling_json(raw):
    try:
        spec = json.loads(raw)
    except Exception as exc:
        raise ValueError("Mold tooling definition is not valid JSON: {}".format(exc))
    return validate_mold_tooling_spec(spec)


def build_mold_tooling_assembly(doc, spec):
    """Create plate stack, guide system, fastener envelopes, ejectors and cooling cuts."""
    import FreeCAD as App
    import Part
    config = validate_mold_tooling_spec(spec)
    plate_shapes = {}
    plate_objects = {}
    created = []
    group = doc.addObject("App::DocumentObjectGroup", "WaxMoldToolingAssembly")
    group.Label = "WaxMold — Mold tooling assembly"
    try:
        for plate in config["plates"]:
            x0 = plate["x"] - plate["width"] / 2.0
            y0 = plate["y"] - plate["length"] / 2.0
            shape = Part.makeBox(plate["width"], plate["length"], plate["thickness"], App.Vector(x0, y0, plate["z"]))
            # Drill guide, fastener and ejector clearance holes into the plate body.
            for guide in config["guides"]:
                if plate["id"] in guide["pin_hosts"]:
                    shape = shape.cut(Part.makeCylinder(guide["hole_d"]/2.0, plate["thickness"], App.Vector(guide["x"], guide["y"], plate["z"])))
                if plate["id"] in guide["bush_hosts"]:
                    shape = shape.cut(Part.makeCylinder(guide["bush_hole"]/2.0, plate["thickness"], App.Vector(guide["x"], guide["y"], plate["z"])))
            for fastener in config["fasteners"]:
                if plate["id"] in fastener["host_ids"]:
                    shape = shape.cut(Part.makeCylinder(fastener["clearance_d"]/2.0, plate["thickness"], App.Vector(fastener["x"], fastener["y"], plate["z"])))
            for ejector in config["ejectors"]:
                if plate["id"] in ejector["host_ids"]:
                    shape = shape.cut(Part.makeCylinder(ejector["hole"]/2.0, plate["thickness"], App.Vector(ejector["x"], ejector["y"], plate["z"])))
            for circuit in config["cooling"]:
                if circuit["plate_id"] != plate["id"]:
                    continue
                cutters = []
                route = circuit["points"]
                radius = circuit["diameter"] / 2.0
                for first, second in zip(route[:-1], route[1:]):
                    a, b = App.Vector(*first), App.Vector(*second)
                    vector = b - a
                    if vector.Length <= 1e-7:
                        raise ValueError("Cooling circuit {} contains a zero-length segment.".format(circuit["id"]))
                    cutters.append(Part.makeCylinder(radius, vector.Length, a, vector))
                for point in route[1:-1]:
                    cutters.append(Part.makeSphere(radius, App.Vector(*point)))
                cutter = cutters[0]
                for item in cutters[1:]:
                    cutter = cutter.fuse(item)
                shape = shape.cut(cutter)
            if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
                raise RuntimeError("Plate {} became invalid or fragmented after tooling cuts.".format(plate["id"]))
            obj = doc.addObject("Part::Feature", "WaxMoldPlate_" + plate["id"])
            obj.Label = "{} — {}".format(plate["name"], plate["role"])
            obj.Shape = shape
            obj.addProperty("App::PropertyString", "PlateID", "WaxMold"); obj.PlateID = plate["id"]
            obj.addProperty("App::PropertyString", "PlateRole", "WaxMold"); obj.PlateRole = plate["role"]
            obj.addProperty("App::PropertyLength", "Thickness", "WaxMold"); obj.Thickness = plate["thickness"]
            obj.addProperty("App::PropertyString", "ToolingSource", "WaxMold"); obj.ToolingSource = "WaxMold schema v1; dimensions user-supplied in mm"
            group.addObject(obj); created.append(obj)
            plate_shapes[plate["id"]] = shape; plate_objects[plate["id"]] = obj
        def add_solid(name, label, shape, role, source_id):
            if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
                raise RuntimeError("{} geometry is invalid.".format(label))
            obj = doc.addObject("Part::Feature", name)
            obj.Label = label; obj.Shape = shape
            obj.addProperty("App::PropertyString", "ToolingRole", "WaxMold"); obj.ToolingRole = role
            obj.addProperty("App::PropertyString", "ToolingID", "WaxMold"); obj.ToolingID = source_id
            group.addObject(obj); created.append(obj)
            return obj
        for guide in config["guides"]:
            pin = Part.makeCylinder(guide["pin_d"]/2.0, guide["pin_length"], App.Vector(guide["x"], guide["y"], guide["pin_z"]))
            add_solid("WaxMoldGuidePin", "Guide pin — " + guide["id"], pin, "guide_pin", guide["id"])
            outer = Part.makeCylinder(guide["bush_od"]/2.0, guide["bushing_length"], App.Vector(guide["x"], guide["y"], guide["bush_z"]))
            inner = Part.makeCylinder(guide["bush_id"]/2.0, guide["bushing_length"], App.Vector(guide["x"], guide["y"], guide["bush_z"]))
            add_solid("WaxMoldGuideBushing", "Guide bushing — " + guide["id"], outer.cut(inner), "guide_bushing", guide["id"])
        for fastener in config["fasteners"]:
            shaft = Part.makeCylinder(fastener["shaft_d"]/2.0, fastener["length"], App.Vector(fastener["x"], fastener["y"], fastener["z"]))
            head = Part.makeCylinder(fastener["head_d"]/2.0, fastener["head_h"], App.Vector(fastener["x"], fastener["y"], fastener["z"] + fastener["length"]))
            add_solid("WaxMoldFastenerEnvelope", "Fastener envelope — " + fastener["id"], shaft.fuse(head), "fastener_envelope_no_threads", fastener["id"])
        for ejector in config["ejectors"]:
            pin = Part.makeCylinder(ejector["diameter"]/2.0, ejector["z1"]-ejector["z0"], App.Vector(ejector["x"], ejector["y"], ejector["z0"]))
            add_solid("WaxMoldEjectorPin", "Ejector pin — " + ejector["id"], pin, "ejector_pin", ejector["id"])
        group.addProperty("App::PropertyString", "ToolingJSON", "WaxMold"); group.ToolingJSON = json.dumps(config, sort_keys=True, separators=(",", ":"))
        group.addProperty("App::PropertyString", "BillOfMaterialsJSON", "WaxMold")
        bom = {"plate_count": len(config["plates"]), "guide_pin_count": len(config["guides"]), "guide_bushing_count": len(config["guides"]), "fastener_envelope_count": len(config["fasteners"]), "ejector_pin_count": len(config["ejectors"]), "cooling_circuit_count": len(config["cooling"]), "units": "mm", "thread_geometry": "not modeled", "fit_validation": "explicit diameters only; no fit class inferred"}
        group.BillOfMaterialsJSON = json.dumps(bom, sort_keys=True)
        group.addProperty("App::PropertyInteger", "ComponentCount", "WaxMold"); group.ComponentCount = len(created)
        doc.recompute()
        return group, created, bom
    except Exception:
        for obj in reversed(created):
            try: doc.removeObject(obj.Name)
            except Exception: pass
        try: doc.removeObject(group.Name)
        except Exception: pass
        raise

