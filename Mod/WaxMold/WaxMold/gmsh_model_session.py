"""Isolated Gmsh model lifecycle management.

Creates a temporary model without clearing an existing user's Gmsh model,
then removes only the temporary model and restores the previous current model.
Gmsh itself is process-global and not thread-safe; callers must serialize access.
"""
import re


class GmshModelSession:
    """Context manager for an isolated, temporary Gmsh model."""

    def __init__(self, gmsh_module, name="WaxMoldRepair"):
        if gmsh_module is None:
            raise TypeError("A Gmsh module/API instance is required.")
        normalized = str(name).strip()
        if not normalized or not re.match(r"^[A-Za-z0-9_.-]+$", normalized):
            raise ValueError("Temporary Gmsh model name contains invalid characters.")
        self.gmsh = gmsh_module
        self.base_name = normalized
        self.model_name = None
        self.previous_model = None
        self.owns_initialization = False
        self._entered = False

    def __enter__(self):
        if self._entered:
            raise RuntimeError("A GmshModelSession instance cannot be entered twice.")
        gmsh = self.gmsh
        initialized = bool(gmsh.isInitialized())
        if not initialized:
            gmsh.initialize()
            self.owns_initialization = True
        try:
            names = list(gmsh.model.list())
            current = gmsh.model.getCurrent()
            self.previous_model = current if current in names else None
            candidate = self.base_name
            suffix = 1
            while candidate in names:
                candidate = self.base_name + "_" + str(suffix)
                suffix += 1
            self.model_name = candidate
            gmsh.model.add(candidate)
            if gmsh.model.getCurrent() != candidate:
                gmsh.model.setCurrent(candidate)
            self._entered = True
            return self
        except Exception as enter_error:
            cleanup_error = None
            try:
                if self.model_name and self.model_name in gmsh.model.list():
                    gmsh.model.setCurrent(self.model_name)
                    gmsh.model.remove()
                remaining = list(gmsh.model.list())
                if self.previous_model is not None and self.previous_model in remaining:
                    gmsh.model.setCurrent(self.previous_model)
            except Exception as error:
                cleanup_error = error
            if self.owns_initialization:
                try:
                    gmsh.finalize()
                except Exception as error:
                    if cleanup_error is None:
                        cleanup_error = error
                self.owns_initialization = False
            self.model_name = None
            if cleanup_error is not None:
                raise RuntimeError(
                    "Gmsh model setup failed and rollback was incomplete: " +
                    str(cleanup_error)
                ) from enter_error
            raise

    def __exit__(self, exc_type, exc_value, traceback):
        if not self._entered:
            return False
        gmsh = self.gmsh
        cleanup_error = None
        try:
            names = list(gmsh.model.list())
            if self.model_name in names:
                gmsh.model.setCurrent(self.model_name)
                gmsh.model.remove()
            remaining = list(gmsh.model.list())
            if self.previous_model is not None and self.previous_model in remaining:
                gmsh.model.setCurrent(self.previous_model)
        except Exception as error:
            cleanup_error = error
        finally:
            self._entered = False
            if self.owns_initialization:
                try:
                    gmsh.finalize()
                except Exception as error:
                    if cleanup_error is None:
                        cleanup_error = error
                self.owns_initialization = False
        if cleanup_error is not None:
            if exc_value is not None:
                raise RuntimeError(
                    "Gmsh temporary-model cleanup failed: " + str(cleanup_error)
                ) from exc_value
            raise RuntimeError(
                "Gmsh temporary-model cleanup failed: " + str(cleanup_error)
            ) from cleanup_error
        return False
