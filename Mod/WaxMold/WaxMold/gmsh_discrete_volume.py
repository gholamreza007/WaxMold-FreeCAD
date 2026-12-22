"""Create a discrete Gmsh volume entity from one validated closed shell.

This associates a discrete volume with one or more classified surface patches.
It does NOT create a parametrized CAD volume or generate tetrahedra.
Exactly one connected, outward-oriented shell is accepted; nested cavity
shells require an explicit shell-orientation model.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class GmshDiscreteVolumeResult:
    entity_tag: int
    boundary_surface_tags: tuple
    status: str
    warnings: tuple

    def to_dict(self):
        return {
            "entity_tag": self.entity_tag,
            "boundary_surface_tags": list(self.boundary_surface_tags),
            "status": self.status,
            "warnings": list(self.warnings),
        }


class GmshDiscreteVolumeAdapter:
    """Associate one validated connected shell with a discrete volume entity."""

    def __init__(self, gmsh_module):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        self.gmsh = gmsh_module

    @staticmethod
    def _validate_surface(surface_result):
        if isinstance(surface_result, dict):
            get = surface_result.get
        else:
            get = lambda key, default=None: getattr(surface_result, key, default)
        if get("status") != "discrete_surface_imported":
            raise ValueError("A successfully imported discrete surface is required.")
        entity_tag = int(get("entity_tag", 0))
        components = get("connected_components", ())
        if entity_tag <= 0:
            raise ValueError("Discrete surface entity tag must be positive.")
        if not isinstance(components, (tuple, list)) or len(components) != 1:
            raise NotImplementedError(
                "Discrete volume creation currently requires exactly one connected shell."
            )
        if not components[0]:
            raise ValueError("Discrete surface component cannot be empty.")
        raw_tags = get("boundary_surface_tags", (entity_tag,))
        if not isinstance(raw_tags, (tuple, list)) or not raw_tags:
            raise ValueError("At least one boundary surface tag is required.")
        boundary_tags = tuple(int(tag) for tag in raw_tags)
        if any(tag <= 0 for tag in boundary_tags) or len(set(boundary_tags)) != len(boundary_tags):
            raise ValueError("Boundary surface tags must be positive and unique.")
        return entity_tag, boundary_tags

    def create_volume_boundary(self, surface_result, volume_tag=None):
        """Create a dimension-3 discrete entity bounded by the imported surface.

        Gmsh receives the boundary as a signed surface tag. The implementation supports one outward-oriented shell, potentially split
        into multiple parametrizable patches. Nested shells are not interpreted
        as cavities.
        """
        surface_tag, boundary_tags = self._validate_surface(surface_result)
        model = self.gmsh.model
        surfaces = {int(tag) for dim, tag in model.getEntities(2) if int(dim) == 2}
        missing = set(boundary_tags) - surfaces
        if missing:
            raise ValueError("Referenced discrete boundary surfaces do not exist: " + repr(sorted(missing)))

        existing_volumes = {
            int(tag) for dim, tag in model.getEntities(3) if int(dim) == 3
        }
        if volume_tag is not None:
            volume_tag = int(volume_tag)
            if volume_tag <= 0:
                raise ValueError("volume_tag must be positive.")
            if volume_tag in existing_volumes:
                raise ValueError("Requested discrete volume entity tag already exists.")

        actual_tag = int(model.addDiscreteEntity(
            3, -1 if volume_tag is None else volume_tag, list(boundary_tags)))
        if actual_tag <= 0:
            raise RuntimeError("Gmsh returned an invalid discrete volume entity tag.")
        try:
            created = {
                int(tag) for dim, tag in model.getEntities(3) if int(dim) == 3
            }
            if actual_tag not in created:
                raise RuntimeError("Gmsh did not register the discrete volume entity.")
        except Exception as creation_error:
            try:
                model.removeEntities([(3, actual_tag)], True)
            except Exception as cleanup_error:
                raise RuntimeError(
                    "Discrete volume postcondition failed and rollback failed: " +
                    str(cleanup_error)
                ) from creation_error
            raise

        return GmshDiscreteVolumeResult(
            actual_tag, boundary_tags, "discrete_volume_boundary_created",
            (
                "The volume entity references one validated outward-oriented shell, possibly split into multiple patches.",
                "No CAD parametrization, tetrahedral generation, or geometric boundary-deviation check was performed.",
                "Nested cavities and multiple boundary shells are not supported by this adapter.",
            ),
        )
