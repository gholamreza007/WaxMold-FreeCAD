"""Read named linear triangular surface groups and node coordinates from ASCII MSH."""
import hashlib
import itertools
import math
import os
from .gmsh_msh_reader import _sections, _required, _read_format
from .gmsh_msh_regions import _physical_names, _v4_entity_physical_tags


_TRIANGLE_NODE_COUNTS = {2: 3}


class GmshMshSurfaceRegionReader:
    """Return surface triangles keyed by exact Physical Group name, plus node coordinates.

    Only linear 3-node triangles are accepted. Unsupported higher-order surface
    elements fail closed when they belong to a 2D entity.
    """
    def __call__(self, path):
        path = os.path.abspath(os.fspath(path))
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        with open(path, "r", encoding="ascii") as stream:
            sections = _sections(stream.read().splitlines())
        version = _read_format(sections)
        names = _physical_names(sections)
        coordinates = {}
        node_rows = _required(sections, "Nodes")
        if version == 2:
            if not node_rows:
                raise ValueError("Empty MSH Nodes section.")
            count = int(node_rows[0].strip())
            if count < 1 or len(node_rows) != count + 1:
                raise ValueError("MSH 2.x node count mismatch.")
            for row in node_rows[1:]:
                fields = row.split()
                if len(fields) != 4:
                    raise ValueError("Malformed MSH 2.x node.")
                tag = int(fields[0])
                xyz = tuple(float(v) for v in fields[1:])
                if tag <= 0 or tag in coordinates or not all(math.isfinite(v) for v in xyz):
                    raise ValueError("Invalid or duplicate MSH node.")
                coordinates[tag] = xyz
        else:
            tokens = " ".join(node_rows).split()
            if len(tokens) < 4:
                raise ValueError("Malformed MSH 4.x Nodes header.")
            block_count, total = int(tokens[0]), int(tokens[1])
            cursor = 4
            parsed = 0
            for _ in range(block_count):
                if cursor + 4 > len(tokens):
                    raise ValueError("Truncated MSH 4.x node block.")
                dim, _entity, parametric, block_size = map(int, tokens[cursor:cursor + 4])
                cursor += 4
                if dim not in (0, 1, 2, 3) or parametric not in (0, 1) or block_size < 0:
                    raise ValueError("Invalid MSH 4.x node block.")
                if cursor + block_size > len(tokens):
                    raise ValueError("Truncated MSH 4.x node tags.")
                tags = [int(v) for v in tokens[cursor:cursor + block_size]]
                cursor += block_size
                width = 3 + (dim if parametric else 0)
                required = block_size * width
                if cursor + required > len(tokens):
                    raise ValueError("Truncated MSH 4.x coordinates.")
                for i, tag in enumerate(tags):
                    xyz = tuple(float(v) for v in tokens[cursor + i * width:cursor + i * width + 3])
                    if tag <= 0 or tag in coordinates or not all(math.isfinite(v) for v in xyz):
                        raise ValueError("Invalid or duplicate MSH 4.x node.")
                    coordinates[tag] = xyz
                cursor += required
                parsed += block_size
            if cursor != len(tokens) or parsed != total or len(coordinates) != total:
                raise ValueError("MSH 4.x node counts mismatch.")

        groups = {}
        seen_element_tags = set()
        element_rows = _required(sections, "Elements")
        if version == 2:
            if not element_rows:
                raise ValueError("Empty MSH Elements section.")
            count = int(element_rows[0].strip())
            if len(element_rows) != count + 1:
                raise ValueError("MSH 2.x element count mismatch.")
            for row in element_rows[1:]:
                fields = row.split()
                if len(fields) < 3:
                    raise ValueError("Malformed MSH 2.x element.")
                tag, element_type, tag_count = map(int, fields[:3])
                if tag <= 0 or tag in seen_element_tags:
                    raise ValueError("Invalid or duplicate MSH element tag.")
                seen_element_tags.add(tag)
                if tag_count < 0 or len(fields) < 3 + tag_count:
                    raise ValueError("Malformed MSH element tags.")
                physical_tag = int(fields[3]) if tag_count >= 1 else 0
                named_surface = (2, physical_tag) in names
                if named_surface and element_type != 2:
                    raise NotImplementedError(
                        "Named contact surfaces must use linear 3-node triangles only.")
                if element_type not in _TRIANGLE_NODE_COUNTS:
                    if element_type in (9, 20, 21, 22, 23, 24, 25):
                        raise NotImplementedError("Higher-order surface triangles are not supported.")
                    continue
                if tag_count < 2 or len(fields) != 3 + tag_count + 3:
                    raise ValueError("Malformed linear surface triangle.")
                physical, entity = int(fields[3]), int(fields[4])
                nodes = tuple(int(v) for v in fields[3 + tag_count:])
                if tag <= 0 or any(n not in coordinates for n in nodes):
                    raise ValueError("Invalid surface element or missing node.")
                name = names.get((2, physical))
                if name:
                    groups.setdefault(name, []).append({"element_tag": tag, "entity_tag": entity,
                                                        "physical_tag": physical, "nodes": nodes})
        else:
            entities = _v4_entity_physical_tags(sections)
            if not element_rows:
                raise ValueError("Empty MSH 4.x Elements section.")
            header = element_rows[0].split()
            if len(header) != 4:
                raise ValueError("Malformed MSH 4.x Elements header.")
            blocks, total = int(header[0]), int(header[1])
            rows, cursor, parsed = element_rows[1:], 0, 0
            for _ in range(blocks):
                if cursor >= len(rows):
                    raise ValueError("Truncated MSH 4.x element blocks.")
                dim, entity, etype, size = map(int, rows[cursor].split())
                cursor += 1
                if size < 0:
                    raise ValueError("Invalid MSH 4.x element block size.")
                physical_tags = entities.get((dim, entity), ())
                group_names = [names[(2, p)] for p in physical_tags if (2, p) in names] if dim == 2 else []
                if group_names and etype != 2:
                    raise NotImplementedError(
                        "Named contact surfaces must use linear 3-node triangles only.")
                for _ in range(size):
                    if cursor >= len(rows):
                        raise ValueError("Truncated MSH 4.x element block.")
                    fields = rows[cursor].split()
                    cursor += 1
                    if not fields:
                        raise ValueError("Empty MSH 4.x element record.")
                    element_tag = int(fields[0])
                    if element_tag <= 0 or element_tag in seen_element_tags:
                        raise ValueError("Invalid or duplicate MSH element tag.")
                    seen_element_tags.add(element_tag)
                    if dim == 2 and etype == 2:
                        if len(fields) != 4:
                            raise ValueError("Malformed MSH 4.x triangle.")
                        tag = int(fields[0])
                        nodes = tuple(int(v) for v in fields[1:])
                        if tag <= 0 or any(n not in coordinates for n in nodes):
                            raise ValueError("Invalid surface element or missing node.")
                        for name in group_names:
                            groups.setdefault(name, []).append({"element_tag": tag, "entity_tag": entity,
                                "physical_tags": tuple(physical_tags), "nodes": nodes})
                    parsed += 1
            if cursor != len(rows) or parsed != total:
                raise ValueError("MSH 4.x element counts mismatch.")
        if not groups:
            raise ValueError("MSH contains no named linear triangular surface groups.")
        for name, triangles in groups.items():
            seen_faces = set()
            seen_tags = set()
            for triangle in triangles:
                nodes = tuple(triangle["nodes"])
                canonical = tuple(sorted(nodes))
                if len(set(nodes)) != 3 or canonical in seen_faces or triangle["element_tag"] in seen_tags:
                    raise ValueError("Physical surface group contains duplicate or invalid triangles: " + name)
                seen_faces.add(canonical)
                seen_tags.add(triangle["element_tag"])
        return {"groups": groups, "coordinates": coordinates}


_LENGTH_TO_M = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "in": 0.0254}


def resolve_contact_surface_pairs(surface_data, contact_interfaces, physical_region_map,
                                   coordinate_unit, contact_conductance_models=None,
                                   contact_surface_group_map=None):
    """Resolve two named surface groups into coincident duplicate-node solver faces.

    physical_region_map maps exact MSH Physical Group names to geometry-region IDs.
    Every triangle on either contact side must have exactly one geometric counterpart.
    """
    from .thermal_analysis_contract import ThermalContactInterface
    if coordinate_unit not in _LENGTH_TO_M:
        raise ValueError("Unsupported coordinate unit for contact surface resolution.")
    if not isinstance(surface_data, dict) or not isinstance(surface_data.get("groups"), dict):
        raise TypeError("surface_data must come from GmshMshSurfaceRegionReader.")
    groups = surface_data["groups"]
    coordinates = surface_data.get("coordinates", {})
    interfaces = tuple(contact_interfaces)
    if any(not isinstance(item, ThermalContactInterface) for item in interfaces):
        raise TypeError("contact_interfaces must contain ThermalContactInterface records.")
    interface_names = [item.name for item in interfaces]
    if len(interface_names) != len(set(interface_names)):
        raise ValueError("Contact interface names must be unique.")
    if not isinstance(physical_region_map, dict) or not physical_region_map:
        raise ValueError("Explicit physical-name to geometry-region mapping is required.")
    region_to_names = {}
    for name, region in physical_region_map.items():
        if not str(name).strip() or not str(region).strip():
            raise ValueError("Physical names and geometry-region IDs must be non-empty.")
        region_to_names.setdefault(str(region), []).append(str(name))
    models = contact_conductance_models or {}
    scale = _LENGTH_TO_M[coordinate_unit]

    def xyz(node):
        if node not in coordinates:
            raise ValueError("Contact surface references a missing mesh node.")
        point = tuple(float(v) for v in coordinates[node])
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError("Contact surface node coordinates must be finite 3D points.")
        return tuple(v * scale for v in point)

    def match(a, b, tolerance):
        remaining = list(b)
        for node_a in a:
            point_a = xyz(node_a)
            candidates = [node_b for node_b in remaining
                          if math.dist(point_a, xyz(node_b)) <= tolerance]
            if len(candidates) != 1:
                return None
            remaining.remove(candidates[0])
        return tuple(remaining) if not remaining else ()

    resolved = []
    used_group_pairs = set()
    explicit_group_map = contact_surface_group_map or {}
    if not isinstance(explicit_group_map, dict):
        raise TypeError("contact_surface_group_map must be a mapping.")
    unknown_selectors = set(explicit_group_map) - set(interface_names)
    if unknown_selectors:
        raise ValueError("Contact surface selectors reference unknown interface names.")
    for interface in interfaces:
        names_a = region_to_names.get(interface.side_a_geometry_tag, [])
        names_b = region_to_names.get(interface.side_b_geometry_tag, [])
        if interface.name in explicit_group_map or interface.side_a_surface_group:
            selection = explicit_group_map.get(interface.name, {
                "side_a": interface.side_a_surface_group,
                "side_b": interface.side_b_surface_group})
            if isinstance(selection, dict):
                if set(selection) != {"side_a", "side_b"}:
                    raise ValueError("Explicit contact group selection requires side_a and side_b.")
                name_a, name_b = selection["side_a"], selection["side_b"]
            elif isinstance(selection, (tuple, list)) and len(selection) == 2:
                name_a, name_b = selection
            else:
                raise ValueError("Explicit contact group selection must contain two group names.")
            if name_a not in names_a or name_b not in names_b:
                raise ValueError("Selected surface groups do not map to the declared contact geometry sides.")
        else:
            if len(names_a) != 1 or len(names_b) != 1:
                raise ValueError("Each contact side must map to exactly one named MSH surface group; "
                                 "provide contact_surface_group_map when a region has multiple contact patches.")
            name_a, name_b = names_a[0], names_b[0]
        if name_a not in groups or name_b not in groups:
            raise ValueError("A declared contact surface group is absent from the MSH artifact.")
        group_key = tuple(sorted((name_a, name_b)))
        if group_key in used_group_pairs:
            raise ValueError("Duplicate contact interface references the same surface groups.")
        used_group_pairs.add(group_key)
        triangles_a, triangles_b = groups[name_a], groups[name_b]
        if not triangles_a or len(triangles_a) != len(triangles_b):
            raise ValueError("Contact surface groups must contain equal non-zero triangle counts.")
        tolerance = interface.coordinate_tolerance.base_value
        if not math.isfinite(tolerance) or tolerance <= 0.0:
            raise ValueError("Contact coordinate tolerance must be finite and positive.")
        unmatched = list(triangles_b)
        for triangle_a in triangles_a:
            nodes_a = tuple(triangle_a["nodes"])
            candidates = []
            for triangle_b in unmatched:
                nodes_b = tuple(triangle_b["nodes"])
                if len(set(nodes_a)) != 3 or len(set(nodes_b)) != 3:
                    raise ValueError("Contact triangles must have three distinct node tags.")
                mapping = match(nodes_a, nodes_b, tolerance)
                if mapping == ():
                    candidates.append((triangle_b, nodes_b))
            if len(candidates) != 1:
                raise ValueError("Contact triangle must have exactly one coincident counterpart.")
            triangle_b, nodes_b = candidates[0]
            unmatched.remove(triangle_b)
            same_node_face = set(nodes_a) == set(nodes_b)
            if interface.contact_mode == "perfect_bonded" and not same_node_face:
                raise ValueError("Perfect-bonded contact requires a conformal shared-node interface.")
            if interface.contact_mode == "finite_resistance" and same_node_face:
                raise ValueError("Finite-resistance contact requires duplicated interface node tags.")
            if interface.contact_mode == "undefined":
                conductance = None
            else:
                conductance = interface.conductance
            if interface.conductance_model_id:
                if interface.conductance_model_id not in models:
                    raise KeyError("Missing contact conductance model: " + interface.conductance_model_id)
                conductance = models[interface.conductance_model_id]
            if interface.contact_mode == "finite_resistance" and conductance is None:
                raise ValueError("Finite-resistance contact requires a conductance value or model.")
            resolved.append({"name": interface.name, "contact_mode": interface.contact_mode,
                             "face_a": nodes_a, "face_b": nodes_b,
                             "conductance": conductance,
                             "coordinate_tolerance_m": tolerance,
                             "surface_group_a": name_a, "surface_group_b": name_b,
                             "element_tag_a": triangle_a["element_tag"],
                             "element_tag_b": triangle_b["element_tag"]})
        if unmatched:
            raise ValueError("Unmatched triangles remain on the second contact surface.")
    return resolved



def resolve_contact_surface_pairs_from_msh(
        msh_path, contact_interfaces, surface_region_map, volume_region_map,
        coordinate_unit, contact_conductance_models=None,
        expected_mesh_checksum_sha256=None, contact_surface_group_map=None):
    """Resolve contacts and prove each selected surface triangle is a boundary face
    of exactly one tetrahedron belonging to its declared volume region.

    Surface and volume physical-name maps are explicit. This closes the gap where
    two coincident named surface groups could otherwise be paired even if neither
    surface belonged to the declared material volumes.
    """
    from .gmsh_msh_reader import GmshMshConnectivityReader
    from .gmsh_msh_regions import GmshMshRegionReader

    path = os.path.abspath(os.fspath(msh_path))
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    interfaces = tuple(contact_interfaces)
    if len({item.name for item in interfaces}) != len(interfaces):
        raise ValueError("Contact interface names must be unique.")
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    actual_checksum = digest.hexdigest()
    if expected_mesh_checksum_sha256 is not None:
        if (len(expected_mesh_checksum_sha256) != 64
                or any(c not in "0123456789abcdefABCDEF"
                       for c in expected_mesh_checksum_sha256)):
            raise ValueError("Expected mesh checksum must be a SHA-256 digest.")
        if actual_checksum.lower() != expected_mesh_checksum_sha256.lower():
            raise ValueError("MSH artifact checksum does not match the thermal request.")

    surface_data = GmshMshSurfaceRegionReader()(path)
    connectivity = GmshMshConnectivityReader()(path)
    region_metadata = GmshMshRegionReader()(path)
    if set(connectivity) != set(region_metadata):
        raise ValueError("MSH tetrahedron connectivity and region metadata disagree.")
    if not isinstance(volume_region_map, dict) or not volume_region_map:
        raise ValueError("Explicit volume physical-name to geometry-region mapping is required.")
    normalized_volume_map = {str(name): str(region)
                             for name, region in volume_region_map.items()}
    if any(not name.strip() or not region.strip()
           for name, region in normalized_volume_map.items()):
        raise ValueError("Volume physical names and geometry-region IDs must be non-empty.")

    element_regions = {}
    for element_tag, metadata in region_metadata.items():
        names = tuple(metadata.get("physical_names", ()))
        mapped = {normalized_volume_map[name] for name in names
                  if name in normalized_volume_map}
        if len(mapped) > 1:
            raise ValueError("A tetrahedron belongs to multiple mapped thermal volume regions.")
        element_regions[element_tag] = next(iter(mapped)) if mapped else None

    face_owners = {}
    for element_tag, cell in connectivity.items():
        if len(cell) != 4:
            raise NotImplementedError(
                "Contact boundary ownership currently requires linear 4-node tetrahedra.")
        for face in itertools.combinations(cell, 3):
            face_owners.setdefault(tuple(sorted(face)), []).append(
                (element_tag, element_regions[element_tag]))

    resolved = resolve_contact_surface_pairs(
        surface_data, interfaces, surface_region_map, coordinate_unit,
        contact_conductance_models, contact_surface_group_map)
    topology_by_interface = {}
    for item in resolved:
        topology_by_interface.setdefault(item["name"], set()).add(
            set(item["face_a"]) == set(item["face_b"]))
    if any(len(kinds) != 1 for kinds in topology_by_interface.values()):
        raise ValueError("One contact interface cannot mix shared-node and duplicated-node triangles.")
    selected_groups = set()
    for interface in interfaces:
        selector = (contact_surface_group_map or {}).get(interface.name)
        if selector is None and interface.side_a_surface_group:
            selector = {"side_a": interface.side_a_surface_group,
                        "side_b": interface.side_b_surface_group}
        if selector is None:
            names_a = [name for name, region in surface_region_map.items()
                       if region == interface.side_a_geometry_tag]
            names_b = [name for name, region in surface_region_map.items()
                       if region == interface.side_b_geometry_tag]
            if len(names_a) != 1 or len(names_b) != 1:
                raise ValueError("Ambiguous contact groups require explicit selectors.")
            group_names = (names_a[0], names_b[0])
        elif isinstance(selector, dict):
            group_names = (selector["side_a"], selector["side_b"])
        else:
            group_names = tuple(selector)
        for group_name, expected_region in zip(
                group_names, (interface.side_a_geometry_tag, interface.side_b_geometry_tag)):
            if surface_region_map.get(group_name) != expected_region:
                raise ValueError("Contact surface group maps to the wrong geometry region.")
            if group_name in selected_groups:
                raise ValueError("A contact surface group cannot be reused by multiple interfaces.")
            selected_groups.add(group_name)
            for triangle in surface_data["groups"][group_name]:
                face = tuple(sorted(triangle["nodes"]))
                owners = face_owners.get(face, ())
                same_node_interface = (
                    interface.contact_mode == "perfect_bonded"
                    or interface.contact_mode == "undefined"
                    and next(iter(topology_by_interface[interface.name])))
                if same_node_interface:
                    owner_regions = [owner[1] for owner in owners]
                    if (len(owners) != 2 or owner_regions.count(interface.side_a_geometry_tag) != 1
                            or owner_regions.count(interface.side_b_geometry_tag) != 1):
                        raise ValueError(
                            "Shared-node contact face must be owned by exactly one tetrahedron "
                            "from each declared geometry region.")
                elif len(owners) != 1 or owners[0][1] != expected_region:
                    raise ValueError(
                        "Contact surface triangle is not an external face of exactly one tetrahedron "
                        "in its declared geometry region.")
    return {"contacts": resolved,
            "audit": {"mesh_checksum_sha256": actual_checksum,
                      "tetrahedron_count": len(connectivity),
                      "validated_contact_surface_groups": len(selected_groups),
                      "validated_contact_triangle_count": sum(
                          len(surface_data["groups"][name]) for name in selected_groups),
                      "status": "contact_surface_volume_ownership_validated"}}
