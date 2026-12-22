"""FreeCAD document persistence adapter for WaxMold project contracts.

Engineering metadata is stored in native document properties so it travels with
.FCStd files. This adapter does not replace FreeCAD's native geometry persistence.
"""
import json
from datetime import datetime, timezone
import uuid

import FreeCAD as App

from .project_model import (
    ProjectDocument, ProjectObject, PROJECT_SCHEMA_VERSION,
    OBJECT_SCHEMA_VERSION,
)

ROOT_TYPE = "WaxMoldProject"
OBJECT_TYPE = "WaxMoldEngineeringObject"
ADAPTER_VERSION = 1


def _add_property(obj, property_type, name, group, description):
    if name not in obj.PropertiesList:
        obj.addProperty(property_type, name, group, description)


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _json_dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _json_load(value, fallback):
    if not value:
        return fallback
    return json.loads(value)


def find_project_root(doc):
    roots = [obj for obj in doc.Objects
             if getattr(obj, "WaxMoldType", "") == ROOT_TYPE]
    if len(roots) > 1:
        raise ValueError("Document contains multiple WaxMold project roots.")
    return roots[0] if roots else None


def create_project(doc, name, metadata=None, project_id=None):
    """Create a project root group in an existing FreeCAD document."""
    if doc is None:
        raise ValueError("A FreeCAD document is required.")
    if find_project_root(doc) is not None:
        raise ValueError("This document already contains a WaxMold project.")
    model = ProjectDocument(name=name, metadata=dict(metadata or {}),
                            project_id=project_id or str(uuid.uuid4()))
    root = doc.addObject("App::DocumentObjectGroup", "WaxMoldProject")
    root.Label = "WaxMold Project: " + name
    _add_property(root, "App::PropertyString", "WaxMoldType",
                  "WaxMold", "Identifies the WaxMold project root.")
    _add_property(root, "App::PropertyString", "ProjectId",
                  "WaxMold", "Stable project UUID.")
    _add_property(root, "App::PropertyString", "ProjectName",
                  "WaxMold", "Persistent project name independent of the tree label.")
    _add_property(root, "App::PropertyInteger", "SchemaVersion",
                  "WaxMold", "Project schema version.")
    _add_property(root, "App::PropertyInteger", "ProjectRevision",
                  "WaxMold", "Monotonic project revision.")
    _add_property(root, "App::PropertyString", "CreatedUTC",
                  "WaxMold", "Project creation timestamp in UTC.")
    _add_property(root, "App::PropertyString", "UpdatedUTC",
                  "WaxMold", "Last project metadata update in UTC.")
    _add_property(root, "App::PropertyString", "MetadataJSON",
                  "WaxMold", "Serialized project metadata.")
    _add_property(root, "App::PropertyInteger", "AdapterVersion",
                  "WaxMold", "FreeCAD persistence adapter version.")
    root.WaxMoldType = ROOT_TYPE
    root.ProjectId = model.project_id
    root.SchemaVersion = model.schema_version
    root.ProjectRevision = model.revision
    root.CreatedUTC = model.created_utc
    root.UpdatedUTC = model.updated_utc
    root.MetadataJSON = _json_dump(model.metadata)
    root.AdapterVersion = ADAPTER_VERSION
    doc.recompute()
    return root


def add_project_object(doc, object_type, data, label=None,
                       links=None, object_id=None, revision=1):
    """Persist a versioned engineering object and native links under project root.

    links is an iterable of WaxMold project object IDs, not FreeCAD object names.
    """
    root = find_project_root(doc)
    if root is None:
        raise ValueError("Create a WaxMold project before adding project objects.")
    model_object = ProjectObject(
        object_type=object_type, data=dict(data),
        object_id=object_id or ProjectObject(object_type, {}).object_id,
        revision=revision, links=list(links or []),
    )
    existing = project_objects(doc)
    ids = {getattr(obj, "ObjectId", ""): obj for obj in existing}
    if model_object.object_id in ids:
        raise ValueError("Project object ID already exists.")
    missing = [item for item in model_object.links if item not in ids]
    if missing:
        raise ValueError("Unknown WaxMold object link(s): " + ", ".join(missing))

    obj = doc.addObject("App::FeaturePython", "WaxMoldEngineeringObject")
    obj.Label = label or object_type.replace("_", " ").title()
    _add_property(obj, "App::PropertyString", "WaxMoldType",
                  "WaxMold", "Identifies a WaxMold engineering object.")
    _add_property(obj, "App::PropertyString", "ObjectId",
                  "WaxMold", "Stable project object UUID.")
    _add_property(obj, "App::PropertyString", "DomainType",
                  "WaxMold", "Engineering domain object type.")
    _add_property(obj, "App::PropertyInteger", "SchemaVersion",
                  "WaxMold", "Object schema version.")
    _add_property(obj, "App::PropertyInteger", "ObjectRevision",
                  "WaxMold", "Object revision.")
    _add_property(obj, "App::PropertyString", "DataJSON",
                  "WaxMold", "Serialized domain payload.")
    _add_property(obj, "App::PropertyLinkList", "Dependencies",
                  "WaxMold", "Native links to dependent WaxMold objects.")
    obj.WaxMoldType = OBJECT_TYPE
    obj.ObjectId = model_object.object_id
    obj.DomainType = model_object.object_type
    obj.SchemaVersion = model_object.schema_version
    obj.ObjectRevision = model_object.revision
    obj.DataJSON = _json_dump(model_object.data)
    obj.Dependencies = [ids[item] for item in model_object.links]
    root.addObject(obj)
    root.ProjectRevision = int(root.ProjectRevision) + 1
    root.UpdatedUTC = _utc_now()
    doc.recompute()
    return obj


def add_material_to_project(doc, entry, links=None):
    """Persist a MaterialLibraryEntry as a project object using its stable ID."""
    from .material_library import MaterialLibraryEntry
    if not isinstance(entry, MaterialLibraryEntry):
        raise TypeError("Expected MaterialLibraryEntry.")
    return add_project_object(
        doc, "material", entry.to_dict(), label=entry.record.name,
        links=links, object_id=entry.material_id, revision=entry.revision,
    )


def read_material_from_project(doc, material_id):
    """Reconstruct a MaterialLibraryEntry from a persisted project material."""
    from .material_library import MaterialLibraryEntry
    model = read_project(doc)
    try:
        obj = model.objects[material_id]
    except KeyError:
        raise KeyError("Unknown project material ID: " + str(material_id))
    if obj.object_type != "material":
        raise ValueError("Project object is not a material record.")
    return MaterialLibraryEntry.from_dict(obj.data)


def add_wax_process_recipe_to_project(doc, recipe):
    """Persist a WaxProcessRecipe and link its referenced material records."""
    from .wax_process import WaxProcessRecipe
    if not isinstance(recipe, WaxProcessRecipe):
        raise TypeError("Expected WaxProcessRecipe.")
    material_ids = [item for item in
                    (recipe.wax_material_id, recipe.mold_material_id) if item]
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    missing = [item for item in material_ids if item not in existing]
    if missing:
        raise ValueError("Recipe materials must be stored in this project first: " +
                         ", ".join(missing))
    return add_project_object(
        doc, "wax_process_recipe", recipe.to_dict(), label=recipe.name,
        links=material_ids, object_id=recipe.recipe_id,
        revision=recipe.revision,
    )


def read_wax_process_recipe_from_project(doc, recipe_id):
    """Reconstruct a typed wax process recipe from the native project object."""
    from .wax_process import WaxProcessRecipe
    model = read_project(doc)
    try:
        obj = model.objects[recipe_id]
    except KeyError:
        raise KeyError("Unknown wax-process recipe ID: " + str(recipe_id))
    if obj.object_type != "wax_process_recipe":
        raise ValueError("Project object is not a wax-process recipe.")
    return WaxProcessRecipe.from_dict(obj.data)


def add_feed_network_to_project(doc, network, material_ids=None):
    """Persist a FeedNetwork and optionally link material records in the project."""
    from .feed_network import FeedNetwork
    if not isinstance(network, FeedNetwork):
        raise TypeError("Expected FeedNetwork.")
    links = list(material_ids or [])
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    missing = [item for item in links
               if item not in existing or existing[item].DomainType != "material"]
    if missing:
        raise ValueError("Feed network material links must reference project materials: " +
                         ", ".join(missing))
    return add_project_object(
        doc, "wax_feed_network", network.to_dict(), label=network.name,
        links=links, object_id=network.network_id, revision=network.revision,
    )


def read_feed_network_from_project(doc, network_id):
    """Reconstruct a typed FeedNetwork from the native project object."""
    from .feed_network import FeedNetwork
    model = read_project(doc)
    try:
        obj = model.objects[network_id]
    except KeyError:
        raise KeyError("Unknown feed network ID: " + str(network_id))
    if obj.object_type != "wax_feed_network":
        raise ValueError("Project object is not a wax feed network.")
    return FeedNetwork.from_dict(obj.data)


def add_wax_rheology_model_to_project(doc, model):
    """Persist a WaxRheologyModel and link its source wax material."""
    from .wax_rheology import WaxRheologyModel
    if not isinstance(model, WaxRheologyModel):
        raise TypeError("Expected WaxRheologyModel.")
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    material = existing.get(model.material_id)
    if material is None or material.DomainType != "material":
        raise ValueError("Rheology model must reference a material stored in this project.")
    return add_project_object(
        doc, "wax_rheology_model", model.to_dict(), label=model.name,
        links=[model.material_id], object_id=model.model_id,
        revision=model.revision,
    )


def read_wax_rheology_model_from_project(doc, model_id):
    """Reconstruct a typed wax rheology model from project persistence."""
    from .wax_rheology import WaxRheologyModel
    model = read_project(doc)
    try:
        obj = model.objects[model_id]
    except KeyError:
        raise KeyError("Unknown wax rheology model ID: " + str(model_id))
    if obj.object_type != "wax_rheology_model":
        raise ValueError("Project object is not a wax rheology model.")
    return WaxRheologyModel.from_dict(obj.data)


def add_wax_flow_analysis_request_to_project(doc, request):
    """Persist a solver-neutral WaxFlowAnalysisRequest with native dependencies."""
    from .solver_interface import WaxFlowAnalysisRequest
    if not isinstance(request, WaxFlowAnalysisRequest):
        raise TypeError("Expected WaxFlowAnalysisRequest.")
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    expected = {
        request.feed_network_id: "wax_feed_network",
        request.wax_material_id: "material",
        request.rheology_model_id: "wax_rheology_model",
        request.process_recipe_id: "wax_process_recipe",
    }
    missing = [object_id for object_id, kind in expected.items()
               if object_id not in existing or existing[object_id].DomainType != kind]
    if missing:
        raise ValueError("Analysis request dependencies are missing or have wrong types: " +
                         ", ".join(missing))
    return add_project_object(
        doc, "wax_flow_analysis_request", request.to_dict(),
        label=request.name, links=list(expected),
        object_id=request.request_id, revision=request.revision,
    )


def read_wax_flow_analysis_request_from_project(doc, request_id):
    """Reconstruct a typed solver-neutral wax-flow request from the project."""
    from .solver_interface import WaxFlowAnalysisRequest
    model = read_project(doc)
    try:
        obj = model.objects[request_id]
    except KeyError:
        raise KeyError("Unknown wax-flow analysis request ID: " + str(request_id))
    if obj.object_type != "wax_flow_analysis_request":
        raise ValueError("Project object is not a wax-flow analysis request.")
    return WaxFlowAnalysisRequest.from_dict(obj.data)


def add_mesh_artifact_to_project(doc, mesh_artifact, dependency_ids=None):
    """Persist a mesh artifact and optionally link its analysis/request records."""
    from .mesh_model import MeshArtifact
    if not isinstance(mesh_artifact, MeshArtifact):
        raise TypeError("Expected MeshArtifact.")
    links = list(dependency_ids or [])
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    missing = [item for item in links if item not in existing]
    if missing:
        raise ValueError("Mesh dependencies must exist in this project: " +
                         ", ".join(missing))
    return add_project_object(
        doc, "mesh_artifact", mesh_artifact.to_dict(),
        label=mesh_artifact.name, links=links,
        object_id=mesh_artifact.mesh_id, revision=mesh_artifact.revision,
    )


def read_mesh_artifact_from_project(doc, mesh_id):
    """Reconstruct a typed mesh artifact from the native project object."""
    from .mesh_model import MeshArtifact
    model = read_project(doc)
    try:
        obj = model.objects[mesh_id]
    except KeyError:
        raise KeyError("Unknown mesh artifact ID: " + str(mesh_id))
    if obj.object_type != "mesh_artifact":
        raise ValueError("Project object is not a mesh artifact.")
    return MeshArtifact.from_dict(obj.data)


def add_mesh_generation_request_to_project(doc, request):
    """Persist a geometry-to-mesh request linked to its wax-flow analysis."""
    from .mesh_adapter import MeshGenerationRequest
    if not isinstance(request, MeshGenerationRequest):
        raise TypeError("Expected MeshGenerationRequest.")
    existing = {obj.ObjectId: obj for obj in project_objects(doc)}
    analysis = existing.get(request.analysis_request_id)
    if analysis is None or analysis.DomainType != "wax_flow_analysis_request":
        raise ValueError("Mesh generation request must link to a project wax-flow analysis request.")
    return add_project_object(
        doc, "mesh_generation_request", request.to_dict(),
        label=request.name, links=[request.analysis_request_id],
        object_id=request.request_id, revision=request.revision,
    )


def read_mesh_generation_request_from_project(doc, request_id):
    """Reconstruct a typed geometry-to-mesh request from the project."""
    from .mesh_adapter import MeshGenerationRequest
    model = read_project(doc)
    try:
        obj = model.objects[request_id]
    except KeyError:
        raise KeyError("Unknown mesh generation request ID: " + str(request_id))
    if obj.object_type != "mesh_generation_request":
        raise ValueError("Project object is not a mesh generation request.")
    return MeshGenerationRequest.from_dict(obj.data)


def project_objects(doc):
    """Return project engineering objects belonging to the project root."""
    root = find_project_root(doc)
    if root is None:
        return []
    return [obj for obj in root.Group
            if getattr(obj, "WaxMoldType", "") == OBJECT_TYPE]


def validate_document(doc):
    """Validate project schema, unique IDs, JSON payloads and dependency links."""
    root = find_project_root(doc)
    if root is None:
        raise ValueError("No WaxMold project root exists in this document.")
    if int(root.SchemaVersion) != PROJECT_SCHEMA_VERSION:
        raise ValueError("Unsupported WaxMold project schema version.")
    if int(root.AdapterVersion) != ADAPTER_VERSION:
        raise ValueError("Unsupported WaxMold FreeCAD adapter version.")
    ids = {}
    for obj in project_objects(doc):
        if int(obj.SchemaVersion) != OBJECT_SCHEMA_VERSION:
            raise ValueError("Unsupported object schema: " + obj.Label)
        if obj.ObjectId in ids:
            raise ValueError("Duplicate WaxMold object ID: " + obj.ObjectId)
        ids[obj.ObjectId] = obj
        _json_load(obj.DataJSON, {})
    for obj in ids.values():
        for dependency in obj.Dependencies:
            if getattr(dependency, "ObjectId", "") not in ids:
                raise ValueError("Broken dependency link on " + obj.Label)
    _json_load(root.MetadataJSON, {})
    return True


def read_project(doc):
    """Reconstruct the pure-Python project model from native FreeCAD properties."""
    validate_document(doc)
    root = find_project_root(doc)
    objects = {}
    for obj in project_objects(doc):
        objects[obj.ObjectId] = ProjectObject(
            object_type=obj.DomainType,
            object_id=obj.ObjectId,
            revision=int(obj.ObjectRevision),
            schema_version=int(obj.SchemaVersion),
            data=_json_load(obj.DataJSON, {}),
            links=[dependency.ObjectId for dependency in obj.Dependencies],
        )
    return ProjectDocument(
        name=root.ProjectName,
        project_id=root.ProjectId,
        schema_version=int(root.SchemaVersion),
        revision=int(root.ProjectRevision),
        created_utc=root.CreatedUTC,
        updated_utc=root.UpdatedUTC,
        metadata=_json_load(root.MetadataJSON, {}),
        objects=objects,
    )


def update_project_metadata(doc, metadata):
    """Replace project metadata and advance the project revision."""
    root = find_project_root(doc)
    if root is None:
        raise ValueError("No WaxMold project exists in this document.")
    _json_dump(metadata)
    root.MetadataJSON = _json_dump(metadata)
    root.ProjectRevision = int(root.ProjectRevision) + 1
    root.UpdatedUTC = _utc_now()
    doc.recompute()
    return root


def remove_project_object(doc, object_id):
    """Remove an unreferenced engineering object from the project."""
    root = find_project_root(doc)
    if root is None:
        raise ValueError("No WaxMold project exists in this document.")
    matches = [obj for obj in project_objects(doc)
               if obj.ObjectId == object_id]
    if len(matches) != 1:
        raise KeyError(object_id)
    target = matches[0]
    dependents = [obj.Label for obj in project_objects(doc)
                  if target in obj.Dependencies]
    if dependents:
        raise ValueError("Object is referenced by: " + ", ".join(dependents))
    root.removeObject(target)
    doc.removeObject(target.Name)
    root.ProjectRevision = int(root.ProjectRevision) + 1
    root.UpdatedUTC = ProjectDocument(name="timestamp").updated_utc
    doc.recompute()
