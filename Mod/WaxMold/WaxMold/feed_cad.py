"""FreeCAD CAD adapter for connected wax-feed networks and vent grooves.

The graph and dimensions are stored as explicit JSON parameters. Feed paths
are swept as solids, joined at graph nodes and checked as a single valid solid.
Vent grooves are cut into a copied mold solid; the source object is never edited.
"""
import json
import math
import FreeCAD as App
import Part
from .feed_network import FeedNetwork, FeedComponentType, CrossSectionType
from .units import Quantity


def _vector(point):
    return App.Vector(float(point[0]), float(point[1]), float(point[2]))


def _to_mm(value, unit):
    return Quantity(float(value), unit).to("mm").value


def _path_wire(points):
    vectors = [_vector(point) for point in points]
    for first, second in zip(vectors, vectors[1:]):
        if (second-first).Length <= 1e-7:
            raise ValueError("Route contains coincident consecutive points.")
    if len(vectors) == 2:
        edge = Part.makeLine(vectors[0], vectors[1])
    else:
        curve = Part.BSplineCurve()
        curve.interpolate(vectors)
        edge = curve.toShape()
    wire = Part.Wire([edge])
    if wire.isNull() or not wire.isValid():
        raise RuntimeError("Could not construct a valid route spine.")
    return wire, vectors


def _section_dimensions(section):
    dims = {key: value.to("mm").value
            for key, value in section.dimensions.items()}
    if section.section_type == CrossSectionType.CIRCULAR:
        return "circle", dims["diameter"]
    if section.section_type == CrossSectionType.RECTANGULAR:
        return "rectangle", (dims["width"], dims["height"])
    return "trapezoid", (dims["top_width"], dims["bottom_width"], dims["height"])


def _local_frame(tangent, orientation_deg=0.0):
    tangent = App.Vector(tangent)
    if tangent.Length <= 1e-9:
        raise ValueError("Cannot orient a section on a zero tangent.")
    tangent.normalize()
    reference = App.Vector(0, 0, 1)
    if abs(tangent.dot(reference)) > 0.95:
        reference = App.Vector(0, 1, 0)
    u = tangent.cross(reference)
    u.normalize()
    v = tangent.cross(u)
    v.normalize()
    angle = math.radians(float(orientation_deg))
    rotated_u = u*math.cos(angle) + v*math.sin(angle)
    rotated_v = v*math.cos(angle) - u*math.sin(angle)
    return rotated_u, rotated_v


def _profile_wire(point, tangent, section):
    kind, dimensions = _section_dimensions(section)
    u, v = _local_frame(tangent, section.orientation_deg)
    if kind == "circle":
        edge = Part.makeCircle(dimensions*0.5, point, tangent)
        return Part.Wire([edge])
    if kind == "rectangle":
        width, height = dimensions
        corners = [point-u*width/2-v*height/2,
                   point+u*width/2-v*height/2,
                   point+u*width/2+v*height/2,
                   point-u*width/2+v*height/2]
    else:
        top, bottom, height = dimensions
        corners = [point-u*bottom/2-v*height/2,
                   point+u*bottom/2-v*height/2,
                   point+u*top/2+v*height/2,
                   point-u*top/2+v*height/2]
    return Part.Wire(Part.makePolygon(corners+[corners[0]]).Edges)


def _endpoint_tangent(points, at_start):
    if at_start:
        tangent = points[1]-points[0]
    else:
        tangent = points[-1]-points[-2]
    if tangent.Length <= 1e-9:
        raise ValueError("Route endpoint has no usable tangent.")
    tangent.normalize()
    return tangent


def _sweep_segment(segment):
    wire, points = _path_wire(segment.centerline)
    if len(segment.sections) not in (1, len(points)):
        raise ValueError("Section count must be one or match all route control points.")
    if len(segment.sections) == 1:
        profiles = [_profile_wire(points[0], _endpoint_tangent(points, True), segment.sections[0])]
    else:
        profiles = []
        for index, point in enumerate(points):
            if index == 0:
                tangent = points[1]-points[0]
            elif index == len(points)-1:
                tangent = points[-1]-points[-2]
            else:
                tangent = points[index+1]-points[index-1]
            profiles.append(_profile_wire(point, tangent, segment.sections[index]))
    shape = wire.makePipeShell(profiles, True, True)
    if shape.isNull() or not shape.isValid() or not shape.Solids:
        raise RuntimeError("Sweep failed for feed segment {!r}.".format(segment.name))
    return shape


def _node_connector_radius(network, node_id):
    radii = []
    for segment in network.segments.values():
        if node_id not in (segment.start_node_id, segment.end_node_id):
            continue
        section = segment.sections[0 if node_id == segment.start_node_id else -1]
        kind, dimensions = _section_dimensions(section)
        if kind == "circle":
            radii.append(dimensions*0.5)
        elif kind == "rectangle":
            radii.append(0.5*math.hypot(*dimensions))
        else:
            top, bottom, height = dimensions
            radii.append(0.5*math.hypot(max(top, bottom), height))
    return max(radii) if radii else 0.0


def build_feed_network_shape(network, boolean_fuzzy_tolerance=1e-7):
    """Build and validate one fused solid from a connected FeedNetwork.

    Junction spheres deliberately provide overlap for robust boolean joining.
    They create local rounded junction bulbs; inspect these at branches and
    apply a designed blend/fillet where a production flow passage requires it.
    """
    if not isinstance(network, FeedNetwork):
        raise TypeError("network must be a FeedNetwork.")
    network.validate()
    network.validate_flow_topology(require_sprue_gate=True)
    audit = network.audit()
    if not network.segments:
        raise ValueError("Feed network contains no segments.")
    if audit["isolated_node_ids"] or audit["disconnected"]:
        raise ValueError("Feed network must be one connected graph without isolated nodes.")
    if not any(s.component_type == FeedComponentType.SPRUE for s in network.segments.values()):
        raise ValueError("Wax feed network requires at least one Sprue segment.")
    if not any(s.component_type == FeedComponentType.GATE for s in network.segments.values()):
        raise ValueError("Wax feed network requires at least one Gate segment.")
    scale = Quantity(1, network.coordinate_unit).to("mm").value
    solids = []
    for segment in network.segments.values():
        mm_segment = type(segment)(segment.name, segment.component_type,
            segment.start_node_id, segment.end_node_id,
            [(p[0]*scale, p[1]*scale, p[2]*scale) for p in segment.centerline],
            segment.sections, segment.segment_id, segment.notes, "mm")
        solids.append(_sweep_segment(mm_segment))
    for node_id, node in network.nodes.items():
        radius = _node_connector_radius(network, node_id)
        if radius > 0:
            center = _vector(node.position)*scale
            solids.append(Part.makeSphere(radius*1.03, center))
    fused = solids[0]
    for item in solids[1:]:
        fused = fused.fuse(item)
        if fused.isNull():
            raise RuntimeError("Boolean union failed while joining the feed network.")
    try:
        fused = fused.removeSplitter()
    except Exception:
        pass
    if fused.isNull() or not fused.isValid() or len(fused.Solids) != 1:
        raise RuntimeError("Feed network did not resolve to one valid connected solid; inspect route junctions and crossings.")
    return fused


class FeedNetworkFeatureProxy:
    def __getstate__(self):
        return None

    def __setstate__(self, state):
        pass

    def onDocumentRestored(self, obj):
        obj.touch()

    def execute(self, obj):
        payload = str(obj.NetworkJSON)
        network = FeedNetwork.from_json(payload)
        obj.Shape = build_feed_network_shape(network)
        obj.NetworkRevision = int(network.revision)
        obj.TotalRouteLength = Quantity(network.total_length_m, "m").to("mm").value
        obj.TheoreticalChannelVolume = Quantity(network.total_volume_m3, "m3").to("mm3").value
        obj.NodeCount = len(network.nodes)
        obj.SegmentCount = len(network.segments)
        obj.GeometryStatus = "valid_single_solid"

    def onChanged(self, obj, prop):
        if prop == "NetworkJSON" and getattr(obj, "NetworkJSON", ""):
            obj.touch()


class FeedNetworkViewProvider:
    def __getstate__(self):
        return None

    def __setstate__(self, state):
        pass

    def __init__(self, view_object):
        view_object.Proxy = self

    def getIcon(self):
        return ""

    def attach(self, view_object):
        self.ViewObject = view_object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, view_object, prop):
        pass

    def getDisplayModes(self, view_object):
        return []

    def getDefaultDisplayMode(self):
        return "Flat Lines"

    def setDisplayMode(self, mode):
        return mode

    def claimChildren(self):
        return []


def create_feed_network_feature(doc, network, label=None, target_mold_object=None,
                               cavity_object=None, gate_contact_tolerance_mm=0.5):
    shape = build_feed_network_shape(network)
    if cavity_object is not None:
        cavity_shape = cavity_object.Shape
        if cavity_shape.isNull() or not cavity_shape.isValid():
            raise ValueError("Gate-contact reference must be a valid cavity/pattern B-rep.")
        tolerance = float(gate_contact_tolerance_mm)
        if not math.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("Gate contact tolerance must be positive.")
        gate_segments = [segment for segment in network.segments.values()
                         if segment.component_type == FeedComponentType.GATE]
        if not gate_segments:
            raise ValueError("No Gate segments are available for cavity-contact validation.")
        for segment in gate_segments:
            endpoint = network.nodes[segment.end_node_id].position
            vertex = Part.Vertex(_vector(endpoint)*Quantity(1, network.coordinate_unit).to("mm").value)
            distance = float(cavity_shape.distToShape(vertex)[0])
            if distance > tolerance:
                raise ValueError("Gate {!r} end is {:.4f} mm from the cavity surface (tolerance {:.4f} mm).".format(segment.name, distance, tolerance))
    if target_mold_object is not None:
        source = target_mold_object.Shape
        if source.isNull() or not source.isValid() or len(source.Solids) != 1:
            raise ValueError("Feed-channel target must be one valid mold solid.")
        result = source.cut(shape)
        if result.isNull() or not result.isValid() or len(result.Solids) != 1:
            raise RuntimeError("Feed-channel subtraction invalidated or fragmented the mold; revise the route.")
        removed = float(source.Volume)-float(result.Volume)
        if removed <= max(1e-8, float(source.Volume)*1e-12):
            raise RuntimeError("Feed route does not intersect the selected mold half; no channel was cut.")
        cutter = doc.addObject("Part::Feature", "WaxMoldFeedCutter")
        cutter.Label = "{} — feed-channel cutter".format(network.name)
        cutter.Shape = shape
        cutter.ViewObject.Visibility = False
        obj = doc.addObject("Part::Feature", "WaxMoldMoldWithFeed")
        obj.Label = label or "WaxMold — mold half with feed channels"
        obj.Shape = result
        obj.addProperty("App::PropertyLink", "SourceMold", "WaxMold")
        obj.SourceMold = target_mold_object
        obj.addProperty("App::PropertyLink", "FeedCutter", "WaxMold")
        obj.FeedCutter = cutter
        obj.addProperty("App::PropertyString", "NetworkJSON", "WaxMold")
        obj.NetworkJSON = network.to_json(indent=2)
        obj.addProperty("App::PropertyLength", "TotalRouteLength", "WaxMold")
        obj.TotalRouteLength = network.total_length_m*1000.0
        obj.addProperty("App::PropertyVolume", "RemovedVolume", "WaxMold")
        obj.RemovedVolume = removed
        obj.addProperty("App::PropertyString", "GeometryStatus", "WaxMold")
        obj.GeometryStatus = "valid_single_solid; source preserved; inspect gate-to-cavity connection"
        return obj
    obj = doc.addObject("Part::FeaturePython", "WaxMoldFeedNetwork")
    obj.Label = label or "WaxMold — {}".format(network.name)
    obj.addProperty("App::PropertyString", "NetworkJSON", "WaxMold",
                    "Editable source definition for the connected feed network")
    obj.addProperty("App::PropertyInteger", "NetworkRevision", "WaxMold")
    obj.addProperty("App::PropertyLength", "TotalRouteLength", "WaxMold")
    obj.addProperty("App::PropertyVolume", "TheoreticalChannelVolume", "WaxMold")
    obj.addProperty("App::PropertyInteger", "NodeCount", "WaxMold")
    obj.addProperty("App::PropertyInteger", "SegmentCount", "WaxMold")
    obj.addProperty("App::PropertyString", "GeometryStatus", "WaxMold")
    obj.NetworkJSON = network.to_json(indent=2)
    obj.Proxy = FeedNetworkFeatureProxy()
    FeedNetworkViewProvider(obj.ViewObject)
    obj.Shape = shape
    obj.NetworkRevision = network.revision
    obj.TotalRouteLength = network.total_length_m*1000.0
    obj.TheoreticalChannelVolume = network.total_volume_m3*1e9
    obj.NodeCount = len(network.nodes)
    obj.SegmentCount = len(network.segments)
    obj.GeometryStatus = "valid_single_solid"
    return obj


def _vent_cutter(points, surface_normal, width_mm, depth_mm):
    if len(points) < 2:
        raise ValueError("Vent route requires at least two points.")
    normal = _vector(surface_normal)
    if normal.Length <= 1e-9:
        raise ValueError("Vent surface normal cannot be zero.")
    normal.normalize()
    wire, vectors = _path_wire(points)
    tangent = _endpoint_tangent(vectors, True)
    lateral = normal.cross(tangent)
    if lateral.Length <= 1e-9:
        raise ValueError("Vent route tangent is parallel to the supplied surface normal.")
    lateral.normalize()
    half = float(width_mm)*0.5
    depth = float(depth_mm)
    if not math.isfinite(half) or not math.isfinite(depth) or half <= 0 or depth <= 0:
        raise ValueError("Vent width and depth must be positive finite millimetres.")
    p = vectors[0]
    corners = [p-lateral*half, p+lateral*half,
               p+lateral*half-normal*depth,
               p-lateral*half-normal*depth]
    profile = Part.Wire(Part.makePolygon(corners+[corners[0]]).Edges)
    cutter = wire.makePipeShell([profile], True, True)
    if cutter.isNull() or not cutter.isValid() or not cutter.Solids:
        raise RuntimeError("Vent-groove sweep failed.")
    return cutter


def create_vent_groove(doc, target_object, points, surface_normal, width_mm,
                       depth_mm, outlet_reaches_exterior=False,
                       boundary_tolerance_mm=0.2, label="Air vent groove",
                       cavity_object=None):
    """Cut a swept rectangular vent groove into a copy of the selected mold half.

    The final route point must be on an actual B-rep edge within tolerance,
    and the caller must explicitly confirm that this edge is the exterior outlet.
    The source mold object is not modified.
    """
    if target_object is None or not hasattr(target_object, "Shape"):
        raise ValueError("Select one mold-half object as the vent target.")
    source = target_object.Shape
    if source.isNull() or not source.isValid() or len(source.Solids) != 1:
        raise ValueError("Vent target must be one valid mold solid.")
    if not outlet_reaches_exterior:
        raise ValueError("Confirm that the final route point reaches the exterior perimeter before creating the vent.")
    tolerance = float(boundary_tolerance_mm)
    if not math.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("Boundary tolerance must be positive.")
    points = [tuple(float(v) for v in point) for point in points]
    if any(len(p) != 3 or not all(math.isfinite(v) for v in p) for p in points):
        raise ValueError("Vent path coordinates must be finite 3D points in millimetres.")
    normal = _vector(surface_normal)
    if normal.Length <= 1e-9:
        raise ValueError("Vent surface normal cannot be zero.")
    normal.normalize()
    origin = _vector(points[0])
    for point in points[1:]:
        plane_error = abs((_vector(point)-origin).dot(normal))
        if plane_error > tolerance:
            raise ValueError("Current vent CAD supports planar parting-surface routes only; point is {:.4f} mm off the specified plane.".format(plane_error))
    if cavity_object is not None:
        cavity_shape = cavity_object.Shape
        if cavity_shape.isNull() or not cavity_shape.isValid():
            raise ValueError("Vent cavity reference must be a valid B-rep.")
        start_vertex = Part.Vertex(origin)
        cavity_distance = float(cavity_shape.distToShape(start_vertex)[0])
        if cavity_distance > tolerance:
            raise ValueError("Vent inlet is {:.4f} mm from the cavity surface (tolerance {:.4f} mm).".format(cavity_distance, tolerance))
    route_wire, route_vectors = _path_wire(points)
    route_edge = route_wire.Edges[0]
    try:
        route_samples = route_edge.discretize(Number=max(25, len(points)*12))
    except Exception:
        route_samples = route_vectors
    for sample in route_samples:
        sample_vertex = Part.Vertex(App.Vector(sample))
        surface_distance = float(source.distToShape(sample_vertex)[0])
        if surface_distance > tolerance:
            raise ValueError("Vent centerline leaves the selected mold surface by {:.4f} mm (tolerance {:.4f} mm).".format(surface_distance, tolerance))
    outlet = Part.Vertex(_vector(points[-1]))
    edge_distance = min(float(edge.distToShape(outlet)[0]) for edge in source.Edges)
    if edge_distance > tolerance:
        raise ValueError("Vent outlet is not on a mold B-rep edge within the requested tolerance.")
    cutter = _vent_cutter(points, surface_normal, width_mm, depth_mm)
    result = source.cut(cutter)
    if result.isNull() or not result.isValid() or len(result.Solids) != 1:
        raise RuntimeError("Vent groove cut invalidated or fragmented the mold half.")
    removed = float(source.Volume)-float(result.Volume)
    if removed <= max(1e-8, float(source.Volume)*1e-12):
        raise RuntimeError("Vent cutter did not remove measurable material; check the path and normal direction.")
    cut_obj = doc.addObject("Part::Feature", "WaxMoldVentCutter")
    cut_obj.Label = "{} — cutter".format(label)
    cut_obj.Shape = cutter
    cut_obj.ViewObject.Visibility = False
    output = doc.addObject("Part::Feature", "WaxMoldVentedMold")
    output.Label = "{} — vented mold".format(getattr(target_object, "Label", "Mold"))
    output.Shape = result
    output.addProperty("App::PropertyLink", "SourceMold", "WaxMold")
    output.SourceMold = target_object
    output.addProperty("App::PropertyLink", "VentCutter", "WaxMold")
    output.VentCutter = cut_obj
    output.addProperty("App::PropertyLength", "VentWidth", "WaxMold")
    output.VentWidth = float(width_mm)
    output.addProperty("App::PropertyLength", "VentDepth", "WaxMold")
    output.VentDepth = float(depth_mm)
    output.addProperty("App::PropertyLength", "OutletEdgeDistance", "WaxMold")
    output.OutletEdgeDistance = edge_distance
    output.addProperty("App::PropertyVolume", "RemovedVolume", "WaxMold")
    output.RemovedVolume = removed
    output.addProperty("App::PropertyString", "ValidationStatus", "WaxMold")
    output.ValidationStatus = "B-rep valid; one solid; outlet near B-rep edge; process adequacy not validated"
    return output, cut_obj


def network_from_json(payload):
    data = json.loads(payload)
    return FeedNetwork.from_dict(data)


def vent_spec_from_json(payload):
    data = json.loads(payload)
    required = ("points", "surface_normal", "width_mm", "depth_mm")
    if any(key not in data for key in required):
        raise ValueError("Vent JSON requires points, surface_normal, width_mm and depth_mm.")
    return data

