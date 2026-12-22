"""Implicit transient heat conduction on linear tetrahedral meshes.

Uses a lumped enthalpy capacity, elementwise isotropic conductivity, backward
Euler time integration, Picard linearization, and a Jacobi-preconditioned CG
solver. Optional adaptive integration uses full-step/two-half-step estimation.
Coordinates are converted to SI before assembly. Boundary faces are explicit
node-tag triples; positive heat flux is defined into the domain. This remains
a research-grade solver, not a validated industrial CAE.
"""
import math

from .units import Quantity
from .solver_interface import ThermalBoundary, ThermalBoundaryKind


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _matvec(matrix, vector):
    return [math.fsum(value * vector[column] for column, value in row.items())
            for row in matrix]


def _cg(matrix, rhs, tolerance=1e-10, max_iterations=None):
    n = len(rhs)
    if n == 0:
        return [], 0, 0.0
    max_iterations = max_iterations or max(50, 10 * n)
    x = [0.0] * n
    r = list(rhs)
    diagonal = [matrix[i].get(i, 0.0) for i in range(n)]
    if any(not math.isfinite(v) or v <= 0.0 for v in diagonal):
        raise ValueError("Thermal system has a non-positive diagonal; check constraints and mesh.")
    z = [r[i] / diagonal[i] for i in range(n)]
    direction = list(z)
    rz = _dot(r, z)
    rhs_norm = math.sqrt(_dot(rhs, rhs))
    threshold = tolerance * max(rhs_norm, 1e-30)
    if math.sqrt(_dot(r, r)) <= threshold:
        return x, 0, math.sqrt(_dot(r, r))
    for iteration in range(1, max_iterations + 1):
        product = _matvec(matrix, direction)
        denominator = _dot(direction, product)
        if not math.isfinite(denominator) or denominator <= 0.0:
            raise RuntimeError("Conjugate-gradient matrix is not positive definite.")
        alpha = rz / denominator
        x = [x[i] + alpha * direction[i] for i in range(n)]
        r = [r[i] - alpha * product[i] for i in range(n)]
        residual = math.sqrt(_dot(r, r))
        if residual <= threshold:
            return x, iteration, residual
        z = [r[i] / diagonal[i] for i in range(n)]
        next_rz = _dot(r, z)
        beta = next_rz / rz
        direction = [z[i] + beta * direction[i] for i in range(n)]
        rz = next_rz
    raise RuntimeError("Conjugate-gradient solver did not converge.")


class TransientThermalSolver:
    """Solve transient conduction for one homogeneous isotropic material."""
    _LENGTH_TO_M = {"m": 1.0, "cm": 1e-2, "mm": 1e-3, "um": 1e-6, "in": 0.0254}

    def __init__(self, coordinates, tetrahedra, coordinate_unit, density,
                 enthalpy_model, conductivity_model, initial_temperature,
                 boundary_conditions, cg_tolerance=1e-10, cg_max_iterations=None,
                 nonlinear_tolerance=1e-7, nonlinear_max_iterations=50,
                 element_materials=None, contact_interfaces=(),
                 contact_coordinate_tolerance=1e-9):
        self.coordinates = {int(k): tuple(float(v) for v in xyz) for k, xyz in coordinates.items()}
        self.tetrahedra = {int(k): tuple(int(n) for n in cell) for k, cell in tetrahedra.items()}
        self.coordinate_unit = coordinate_unit
        if isinstance(density, Quantity):
            if density.dimension != "density":
                raise ValueError("Density quantity must have kg/m3 dimensions.")
            self.density = density.base_value
        else:
            self.density = None if density is None else float(density)
        self.enthalpy = enthalpy_model
        self.conductivity = conductivity_model
        self.element_material_input = element_materials
        self.contact_interface_input = tuple(contact_interfaces)
        self.contact_coordinate_tolerance = float(contact_coordinate_tolerance)
        self.initial_temperature = dict(initial_temperature)
        self.boundary_conditions = dict(boundary_conditions)
        self.cg_tolerance = float(cg_tolerance)
        self.cg_max_iterations = cg_max_iterations
        self.nonlinear_tolerance = float(nonlinear_tolerance)
        self.nonlinear_max_iterations = int(nonlinear_max_iterations)
        self._validate()
        self.node_tags = tuple(sorted(self.coordinates))
        self.index = {tag: i for i, tag in enumerate(self.node_tags)}
        self.xyz = {tag: tuple(v * self._LENGTH_TO_M[coordinate_unit] for v in xyz)
                    for tag, xyz in self.coordinates.items()}
        self._prepare_elements()
        self._prepare_boundaries()
        self._prepare_contacts()

    def _validate(self):
        if self.coordinate_unit not in self._LENGTH_TO_M:
            raise ValueError("Unsupported coordinate unit.")
        if not self.coordinates or not self.tetrahedra:
            raise ValueError("A non-empty node set and tetrahedral mesh are required.")
        if self.element_material_input is None and (
                self.density is None or not math.isfinite(self.density) or self.density <= 0):
            raise ValueError("Density must be finite and positive in kg/m3 in homogeneous mode.")
        if any(len(xyz) != 3 or not all(math.isfinite(v) for v in xyz) for xyz in self.coordinates.values()):
            raise ValueError("All node coordinates must be finite 3D points.")
        if any(len(cell) != 4 or len(set(cell)) != 4 or any(n not in self.coordinates for n in cell)
               for cell in self.tetrahedra.values()):
            raise ValueError("Only valid 4-node linear tetrahedra are supported.")
        if set(self.initial_temperature) != set(self.coordinates):
            raise ValueError("Initial temperature must be supplied for every mesh node.")
        for value in self.initial_temperature.values():
            if (not isinstance(value, Quantity) or value.dimension != "temperature"
                    or value.base_value <= 0.0):
                raise ValueError("Initial temperatures must be positive absolute-temperature quantities.")
        if not self.boundary_conditions:
            raise ValueError("At least one explicit boundary-face condition is required.")
        if self.cg_tolerance <= 0 or not math.isfinite(self.cg_tolerance):
            raise ValueError("CG tolerance must be finite and positive.")
        if self.cg_max_iterations is not None and (
                isinstance(self.cg_max_iterations, bool) or int(self.cg_max_iterations) != self.cg_max_iterations
                or self.cg_max_iterations < 1):
            raise ValueError("CG iteration limit must be a positive integer.")
        if isinstance(self.nonlinear_max_iterations, bool) or self.nonlinear_max_iterations < 1:
            raise ValueError("Nonlinear iteration limit must be a positive integer.")
        if (not math.isfinite(self.contact_coordinate_tolerance)
                or self.contact_coordinate_tolerance <= 0.0):
            raise ValueError("Contact coordinate tolerance must be finite and positive in metres.")
        if self.nonlinear_tolerance <= 0 or not math.isfinite(self.nonlinear_tolerance):
            raise ValueError("Nonlinear tolerance must be finite and positive.")
        if self.nonlinear_max_iterations < 1:
            raise ValueError("Nonlinear iteration limit must be positive.")

    @staticmethod
    def _det3(a, b, c):
        return (a[0] * (b[1] * c[2] - b[2] * c[1]) -
                a[1] * (b[0] * c[2] - b[2] * c[0]) +
                a[2] * (b[0] * c[1] - b[1] * c[0]))

    def _prepare_elements(self):
        self.elements = []
        self.node_mass = [0.0] * len(self.node_tags)
        self.node_material_terms = [[] for _ in self.node_tags]
        self.element_geometry = {}
        if self.element_material_input is None:
            if self.enthalpy is None or self.conductivity is None:
                raise ValueError("Homogeneous mode requires enthalpy and conductivity models.")
            homogeneous = {"density": self.density, "enthalpy_model": self.enthalpy,
                           "conductivity_model": self.conductivity}
            material_map = {tag: homogeneous for tag in self.tetrahedra}
        else:
            if set(self.element_material_input) != set(self.tetrahedra):
                raise ValueError("Element material map must cover every tetrahedron exactly once.")
            material_map = self.element_material_input
        self.element_materials = {}
        seen_cells = set()
        for tag, cell in self.tetrahedra.items():
            canonical_cell = tuple(sorted(cell))
            if canonical_cell in seen_cells:
                raise ValueError("Duplicate tetrahedral cell connectivity detected.")
            seen_cells.add(canonical_cell)
            p = [self.xyz[n] for n in cell]
            a = tuple(p[1][i] - p[0][i] for i in range(3))
            b = tuple(p[2][i] - p[0][i] for i in range(3))
            c = tuple(p[3][i] - p[0][i] for i in range(3))
            det = self._det3(a, b, c)
            volume = abs(det) / 6.0
            if not math.isfinite(volume) or volume <= 1e-24:
                raise ValueError("Degenerate or near-zero-volume tetrahedron: {}".format(tag))
            # Rows of inverse Jacobian give gradients of N1..N3; N0 closes the sum.
            matrix = ((a[0], b[0], c[0]), (a[1], b[1], c[1]), (a[2], b[2], c[2]))
            inv = self._inverse3(matrix, det)
            grad = [tuple(inv[j][i] for j in range(3)) for i in range(3)]
            grad0 = tuple(-sum(grad[k][i] for k in range(3)) for i in range(3))
            gradients = (grad0,) + tuple(grad)
            raw = material_map[tag]
            if not isinstance(raw, dict) or not {"density", "enthalpy_model", "conductivity_model"} <= set(raw):
                raise ValueError("Each element material requires density, enthalpy_model and conductivity_model.")
            density = raw["density"]
            if isinstance(density, Quantity):
                if density.dimension != "density":
                    raise ValueError("Element density must have kg/m3 dimensions.")
                density = density.base_value
            density = float(density)
            if not math.isfinite(density) or density <= 0.0:
                raise ValueError("Element density must be finite and positive.")
            enthalpy_model = raw["enthalpy_model"]
            conductivity_model = raw["conductivity_model"]
            if not callable(getattr(enthalpy_model, "enthalpy_at", None)) or not callable(
                    getattr(enthalpy_model, "apparent_specific_heat_at", None)):
                raise TypeError("Element enthalpy model does not implement the required thermal interface.")
            if not callable(getattr(conductivity_model, "conductivity_at", None)):
                raise TypeError("Element conductivity model does not implement conductivity_at.")
            self.element_materials[tag] = {"density": density, "enthalpy_model": enthalpy_model,
                                           "conductivity_model": conductivity_model}
            nodal_weight = density * volume / 4.0
            for node in cell:
                idx = self.index[node]
                self.node_mass[idx] += nodal_weight
                self.node_material_terms[idx].append((nodal_weight, enthalpy_model))
            self.elements.append((tag, cell, volume, gradients))
            self.element_geometry[tag] = (volume, gradients)
        if any(m <= 0.0 for m in self.node_mass):
            raise ValueError("Mesh contains isolated nodes without thermal capacity.")

    @staticmethod
    def _inverse3(m, det):
        return (
            ((m[1][1]*m[2][2]-m[1][2]*m[2][1])/det, (m[0][2]*m[2][1]-m[0][1]*m[2][2])/det, (m[0][1]*m[1][2]-m[0][2]*m[1][1])/det),
            ((m[1][2]*m[2][0]-m[1][0]*m[2][2])/det, (m[0][0]*m[2][2]-m[0][2]*m[2][0])/det, (m[0][2]*m[1][0]-m[0][0]*m[1][2])/det),
            ((m[1][0]*m[2][1]-m[1][1]*m[2][0])/det, (m[0][1]*m[2][0]-m[0][0]*m[2][1])/det, (m[0][0]*m[1][1]-m[0][1]*m[1][0])/det)
        )

    def _prepare_boundaries(self):
        face_owners = {}
        for _, cell, _, _ in self.elements:
            for face in ((cell[1], cell[2], cell[3]), (cell[0], cell[3], cell[2]),
                         (cell[0], cell[1], cell[3]), (cell[0], cell[2], cell[1])):
                key = tuple(sorted(face))
                face_owners.setdefault(key, []).append(face)
        external_faces = {key for key, owners in face_owners.items() if len(owners) == 1}
        self.face_owners = face_owners
        nonmanifold = [key for key, owners in face_owners.items() if len(owners) > 2]
        if nonmanifold:
            raise ValueError("Mesh contains non-manifold tetrahedral faces.")
        self.boundaries = []
        assigned_faces = set()
        for face_key, condition in self.boundary_conditions.items():
            key = tuple(sorted(int(n) for n in face_key))
            if len(key) != 3 or len(set(key)) != 3 or key not in face_owners:
                raise ValueError("Boundary condition references a face absent from tetra mesh.")
            if key in assigned_faces:
                raise ValueError("A tetrahedral boundary face cannot receive multiple boundary conditions.")
            if len(face_owners[key]) != 1:
                raise ValueError("Boundary condition cannot be applied to an internal face.")
            if not isinstance(condition, ThermalBoundary):
                raise TypeError("Boundary condition values must be ThermalBoundary objects.")
            points = [self.xyz[n] for n in key]
            u = tuple(points[1][i] - points[0][i] for i in range(3))
            v = tuple(points[2][i] - points[0][i] for i in range(3))
            cross = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
            area = 0.5 * math.sqrt(_dot(cross, cross))
            if area <= 1e-20:
                raise ValueError("Degenerate boundary triangle.")
            self.boundaries.append((key, area, condition))
            assigned_faces.add(key)
        self.external_faces = external_faces
        self.assigned_boundary_faces = assigned_faces
        self.unassigned_boundary_faces = tuple(sorted(external_faces - assigned_faces))

    def _prepare_contacts(self):
        self.contact_interfaces = []
        used_faces = set()
        for item in self.contact_interface_input:
            if not isinstance(item, dict) or not {"face_a", "face_b", "conductance"} <= set(item):
                raise ValueError("Each contact interface requires face_a, face_b and conductance.")
            face_a = tuple(sorted(int(n) for n in item["face_a"]))
            face_b = tuple(sorted(int(n) for n in item["face_b"]))
            if (len(face_a) != 3 or len(face_b) != 3 or len(set(face_a)) != 3
                    or len(set(face_b)) != 3 or set(face_a) & set(face_b)):
                raise ValueError("Contact faces must be distinct three-node triangles.")
            if face_a == face_b or face_a not in self.face_owners or face_b not in self.face_owners:
                raise ValueError("Contact faces must both exist in the tetrahedral mesh.")
            if len(self.face_owners[face_a]) != 1 or len(self.face_owners[face_b]) != 1:
                raise ValueError("Contact faces must be external faces of their respective bodies.")
            if face_a in used_faces or face_b in used_faces:
                raise ValueError("A boundary face cannot belong to multiple contact interfaces.")
            if face_a in self.assigned_boundary_faces or face_b in self.assigned_boundary_faces:
                raise ValueError("Contact faces cannot also carry external boundary conditions.")
            conductance = item["conductance"]
            if isinstance(conductance, Quantity):
                if conductance.dimension != "heat_transfer_coefficient" or conductance.base_value <= 0.0:
                    raise ValueError("Contact conductance must be a positive heat-transfer coefficient.")
                conductance_model = None
                constant_conductance = conductance.base_value
            elif callable(getattr(conductance, "conductance_at", None)):
                conductance_model = conductance
                constant_conductance = None
            else:
                raise TypeError("Contact conductance must be a Quantity or a temperature-dependent contact model.")
            face_tolerance = float(item.get("coordinate_tolerance_m",
                                             self.contact_coordinate_tolerance))
            if not math.isfinite(face_tolerance) or face_tolerance <= 0.0:
                raise ValueError("Per-interface contact coordinate tolerance must be finite and positive in metres.")
            remaining = list(face_b)
            pairs = []
            for node_a in face_a:
                xa = self.xyz[node_a]
                matches = [node_b for node_b in remaining
                           if math.sqrt(_dot(tuple(xa[i] - self.xyz[node_b][i] for i in range(3)),
                                             tuple(xa[i] - self.xyz[node_b][i] for i in range(3))))
                           <= face_tolerance]
                if len(matches) != 1:
                    raise ValueError("Contact faces must have one-to-one coincident vertex coordinates.")
                node_b = matches[0]
                remaining.remove(node_b)
                pairs.append((node_a, node_b))
            if remaining:
                raise ValueError("Contact face vertex correspondence is incomplete.")
            pa = [self.xyz[n] for n in face_a]
            u = tuple(pa[1][i] - pa[0][i] for i in range(3))
            v = tuple(pa[2][i] - pa[0][i] for i in range(3))
            cross = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
            area = 0.5 * math.sqrt(_dot(cross, cross))
            self.contact_interfaces.append({"pairs": tuple(pairs), "area_m2": area,
                                             "conductance_W_m2K": constant_conductance,
                                             "conductance_model": conductance_model,
                                             "face_a": face_a, "face_b": face_b,
                                             "coordinate_tolerance_m": face_tolerance,
                                             "name": str(item.get("name", ""))})
            used_faces.update((face_a, face_b))
        self.unassigned_boundary_faces = tuple(sorted(
            self.external_faces - self.assigned_boundary_faces - used_faces))

    def _assemble_contact_conduction(self, matrix, temperatures):
        for interface in self.contact_interfaces:
            pairs = interface["pairs"]
            if interface["conductance_model"] is None:
                conductance = interface["conductance_W_m2K"]
            else:
                interface_temperature = math.fsum(
                    0.5 * (temperatures[self.index[a]] + temperatures[self.index[b]])
                    for a, b in pairs) / 3.0
                value = interface["conductance_model"].conductance_at(
                    Quantity(interface_temperature, "K"))
                if not isinstance(value, Quantity) or value.dimension != "heat_transfer_coefficient" or value.base_value <= 0.0:
                    raise ValueError("Contact model returned an invalid conductance.")
                conductance = value.base_value
            factor = conductance * interface["area_m2"] / 12.0
            for a, (node_a_i, node_b_i) in enumerate(pairs):
                i_a, i_b = self.index[node_a_i], self.index[node_b_i]
                for b, (node_a_j, node_b_j) in enumerate(pairs):
                    j_a, j_b = self.index[node_a_j], self.index[node_b_j]
                    coefficient = factor * (2.0 if a == b else 1.0)
                    matrix[i_a][j_a] = matrix[i_a].get(j_a, 0.0) + coefficient
                    matrix[i_a][j_b] = matrix[i_a].get(j_b, 0.0) - coefficient
                    matrix[i_b][j_b] = matrix[i_b].get(j_b, 0.0) + coefficient
                    matrix[i_b][j_a] = matrix[i_b].get(j_a, 0.0) - coefficient

    def _assemble_conduction(self, temperatures):
        n = len(self.node_tags)
        matrix = [dict() for _ in range(n)]
        for element_tag, cell, volume, gradients in self.elements:
            tmean = math.fsum(temperatures[self.index[node]] for node in cell) / 4.0
            conductivity_model = self.element_materials[element_tag]["conductivity_model"]
            conductivity = conductivity_model.conductivity_at(Quantity(tmean, "K")).base_value
            for local_i, node_i in enumerate(cell):
                i = self.index[node_i]
                for local_j, node_j in enumerate(cell):
                    j = self.index[node_j]
                    value = conductivity * volume * _dot(gradients[local_i], gradients[local_j])
                    matrix[i][j] = matrix[i].get(j, 0.0) + value
        self._assemble_contact_conduction(matrix, temperatures)
        return matrix

    def _assemble_boundary(self, matrix, rhs, temperatures):
        for face, area, condition in self.boundaries:
            kind = condition.kind
            if kind == ThermalBoundaryKind.ADIABATIC:
                continue
            ids = [self.index[n] for n in face]
            if kind == ThermalBoundaryKind.FIXED_TEMPERATURE:
                continue
            if kind == ThermalBoundaryKind.HEAT_FLUX:
                flux = condition.heat_flux.base_value
                for i in ids:
                    rhs[i] += flux * area / 3.0
            elif kind == ThermalBoundaryKind.CONVECTION:
                h = condition.heat_transfer_coefficient.base_value
                ambient = condition.ambient_temperature.base_value
                for a, i in enumerate(ids):
                    rhs[i] += h * ambient * area / 3.0
                    for b, j in enumerate(ids):
                        coefficient = h * area * (2.0 if a == b else 1.0) / 12.0
                        matrix[i][j] = matrix[i].get(j, 0.0) + coefficient
            elif kind == ThermalBoundaryKind.RADIATION:
                sigma = 5.670374419e-8
                emissivity = condition.emissivity
                surroundings = condition.radiative_temperature.base_value
                face_temperature = math.fsum(temperatures[i] for i in ids) / 3.0
                if face_temperature <= 0.0:
                    raise ValueError("Radiating surface temperature must be above absolute zero.")
                radiative_outflow = emissivity * sigma * (
                    face_temperature ** 4 - surroundings ** 4)
                tangent = 4.0 * emissivity * sigma * face_temperature ** 3
                linearized_load = tangent * face_temperature - radiative_outflow
                for a, i in enumerate(ids):
                    rhs[i] += linearized_load * area / 3.0
                    for b, j in enumerate(ids):
                        coefficient = tangent * area * (2.0 if a == b else 1.0) / 12.0
                        matrix[i][j] = matrix[i].get(j, 0.0) + coefficient

    def _apply_dirichlet(self, matrix, rhs, fixed):
        for index, value in fixed.items():
            for row in range(len(matrix)):
                if row != index and index in matrix[row]:
                    rhs[row] -= matrix[row].pop(index) * value
            matrix[index] = {index: 1.0}
            rhs[index] = value

    def _nodal_enthalpy(self, index, temperature):
        return math.fsum(weight * model.enthalpy_at(Quantity(temperature, "K")).base_value
                         for weight, model in self.node_material_terms[index])

    def _nodal_capacity(self, index, temperature):
        return math.fsum(weight * model.apparent_specific_heat_at(Quantity(temperature, "K")).base_value
                         for weight, model in self.node_material_terms[index])

    def _total_enthalpy(self, temperatures):
        return math.fsum(self._nodal_enthalpy(i, t) for i, t in enumerate(temperatures))

    def _discrete_energy_balance(self, old, new, dt, fixed):
        """Evaluate the backward-Euler energy balance, including Dirichlet reactions."""
        conduction = self._assemble_conduction(new)
        boundary_matrix = [dict(row) for row in conduction]
        boundary_rhs = [0.0] * len(self.node_tags)
        self._assemble_boundary(boundary_matrix, boundary_rhs, new)
        old_h = [self._nodal_enthalpy(i, t) for i, t in enumerate(old)]
        new_h = [self._nodal_enthalpy(i, t) for i, t in enumerate(new)]
        residual = []
        for i in range(len(self.node_tags)):
            spatial = math.fsum(value * new[column] for column, value in boundary_matrix[i].items())
            # _nodal_enthalpy already includes each incident element's
            # rho*V/4 contribution; multiplying by node_mass again would
            # double-count density and volume.
            residual.append((new_h[i] - old_h[i]) / dt
                            + spatial - boundary_rhs[i])
        flux_power = 0.0
        convection_power = 0.0
        radiation_power = 0.0
        for face, area, condition in self.boundaries:
            face_t = math.fsum(new[self.index[n]] for n in face) / 3.0
            if condition.kind == ThermalBoundaryKind.HEAT_FLUX:
                flux_power += condition.heat_flux.base_value * area
            elif condition.kind == ThermalBoundaryKind.CONVECTION:
                convection_power += condition.heat_transfer_coefficient.base_value * area * (
                    condition.ambient_temperature.base_value - face_t)
            elif condition.kind == ThermalBoundaryKind.RADIATION:
                sigma = 5.670374419e-8
                radiation_power += condition.emissivity * sigma * area * (
                    condition.radiative_temperature.base_value ** 4 - face_t ** 4)
        # The eliminated Dirichlet equations carry the reservoir reaction: the
        # unconstrained residual is the external power needed to enforce T_fixed.
        # Free-node residuals should be solver-level zero.
        dirichlet_power = math.fsum(residual[i] for i in fixed)
        external_power = flux_power + convection_power + radiation_power + dirichlet_power
        stored_change = math.fsum(new_h[i] - old_h[i]
                                  for i in range(len(self.node_tags)))
        balance_error = stored_change - external_power * dt
        free_residual = max((abs(residual[i]) for i in range(len(residual)) if i not in fixed), default=0.0)
        return {"stored_energy_change_J": stored_change,
                "heat_flux_energy_J": flux_power * dt,
                "convection_energy_J": convection_power * dt,
                "radiation_energy_J": radiation_power * dt,
                "fixed_temperature_energy_J": dirichlet_power * dt,
                "boundary_energy_J": external_power * dt,
                "balance_error_J": balance_error,
                "maximum_free_equation_residual_W": free_residual}

    def _advance_step(self, old, dt, fixed):
        """Advance one backward-Euler step; caller owns acceptance/rejection."""
        iterate = list(old)
        total_cg_iterations = 0
        residual = 0.0
        for nonlinear_iteration in range(1, self.nonlinear_max_iterations + 1):
            conduction = self._assemble_conduction(iterate)
            matrix = [dict(row) for row in conduction]
            rhs = [0.0] * len(self.node_tags)
            for i, node in enumerate(self.node_tags):
                t_iter = iterate[i]
                capacity = self._nodal_capacity(i, t_iter)
                h_iter = self._nodal_enthalpy(i, t_iter)
                h_old = self._nodal_enthalpy(i, old[i])
                matrix[i][i] = matrix[i].get(i, 0.0) + capacity / dt
                rhs[i] += (capacity * t_iter - h_iter + h_old) / dt
            self._assemble_boundary(matrix, rhs, iterate)
            self._apply_dirichlet(matrix, rhs, fixed)
            candidate, cg_iterations, residual = _cg(
                matrix, rhs, self.cg_tolerance, self.cg_max_iterations)
            total_cg_iterations += cg_iterations
            change = max(abs(candidate[i] - iterate[i]) for i in range(len(candidate)))
            scale = max(1.0, max(abs(v) for v in candidate))
            iterate = candidate
            if change <= self.nonlinear_tolerance * scale:
                return iterate, {"picard_iterations": nonlinear_iteration,
                                 "cg_iterations": total_cg_iterations,
                                 "cg_residual": residual}
        raise RuntimeError("Thermal Picard iteration failed to converge for dt={} s.".format(dt))

    def solve(self, end_time, time_step, output_interval=None, adaptive=False,
              minimum_time_step=None, maximum_time_step=None,
              absolute_temperature_tolerance=1e-3,
              relative_temperature_tolerance=1e-4, safety_factor=0.9,
              maximum_growth=2.0, minimum_shrink=0.2,
              maximum_rejections=12, maximum_steps=100000):
        if isinstance(end_time, Quantity) and end_time.dimension != "time":
            raise ValueError("End time must have time dimensions.")
        if isinstance(time_step, Quantity) and time_step.dimension != "time":
            raise ValueError("Time step must have time dimensions.")
        end_time = end_time.base_value if isinstance(end_time, Quantity) else float(end_time)
        time_step = time_step.base_value if isinstance(time_step, Quantity) else float(time_step)
        if not math.isfinite(end_time) or end_time <= 0 or not math.isfinite(time_step) or time_step <= 0:
            raise ValueError("End time and time step must be finite and positive SI seconds.")
        if output_interval is not None:
            if isinstance(output_interval, Quantity) and output_interval.dimension != "time":
                raise ValueError("Output interval must have time dimensions.")
            output_interval = output_interval.base_value if isinstance(output_interval, Quantity) else float(output_interval)
            if not math.isfinite(output_interval) or output_interval <= 0:
                raise ValueError("Output interval must be finite and positive SI seconds.")
        if not isinstance(adaptive, bool):
            raise TypeError("adaptive must be a boolean.")
        if adaptive:
            if minimum_time_step is None or maximum_time_step is None:
                raise ValueError("Adaptive integration requires explicit minimum and maximum time steps.")
            if ((isinstance(minimum_time_step, Quantity) and minimum_time_step.dimension != "time")
                    or (isinstance(maximum_time_step, Quantity) and maximum_time_step.dimension != "time")):
                raise ValueError("Adaptive minimum and maximum steps must have time dimensions.")
            minimum_time_step = (minimum_time_step.base_value if isinstance(minimum_time_step, Quantity)
                                 else float(minimum_time_step))
            maximum_time_step = (maximum_time_step.base_value if isinstance(maximum_time_step, Quantity)
                                 else float(maximum_time_step))
            if (not math.isfinite(minimum_time_step) or not math.isfinite(maximum_time_step)
                    or minimum_time_step <= 0.0 or maximum_time_step < minimum_time_step
                    or time_step < minimum_time_step or time_step > maximum_time_step):
                raise ValueError("Adaptive time-step bounds must be finite and satisfy min <= initial <= max.")
            if absolute_temperature_tolerance is None:
                absolute_temperature_tolerance = 1e-3
            if isinstance(absolute_temperature_tolerance, Quantity):
                if absolute_temperature_tolerance.unit != "K":
                    raise ValueError("Absolute adaptive temperature tolerance must use kelvin (K).")
                absolute_temperature_tolerance = absolute_temperature_tolerance.base_value
            else:
                absolute_temperature_tolerance = float(absolute_temperature_tolerance)
            relative_temperature_tolerance = float(relative_temperature_tolerance)
            safety_factor = float(safety_factor)
            maximum_growth = float(maximum_growth)
            minimum_shrink = float(minimum_shrink)
            if (not math.isfinite(absolute_temperature_tolerance)
                    or absolute_temperature_tolerance < 0.0
                    or not math.isfinite(relative_temperature_tolerance)
                    or relative_temperature_tolerance < 0.0 or relative_temperature_tolerance > 1.0
                    or absolute_temperature_tolerance == 0.0 and relative_temperature_tolerance == 0.0):
                raise ValueError("Adaptive temperature tolerances must be finite, non-negative and not both zero.")
            if not math.isfinite(safety_factor) or not 0.05 < safety_factor <= 1.0:
                raise ValueError("Adaptive safety_factor must be in (0.05, 1].")
            if not math.isfinite(maximum_growth) or not 1.0 < maximum_growth <= 10.0:
                raise ValueError("Adaptive maximum_growth must be in (1, 10].")
            if not math.isfinite(minimum_shrink) or not 0.01 < minimum_shrink < 1.0:
                raise ValueError("Adaptive minimum_shrink must be in (0.01, 1).")
            if (isinstance(maximum_rejections, bool) or int(maximum_rejections) != maximum_rejections
                    or maximum_rejections < 1 or isinstance(maximum_steps, bool)
                    or int(maximum_steps) != maximum_steps or maximum_steps < 1):
                raise ValueError("Adaptive rejection and step limits must be positive integers.")

        initial = [self.initial_temperature[tag].base_value for tag in self.node_tags]
        temperatures = list(initial)
        fixed = {}
        for face, _, condition in self.boundaries:
            if condition.kind == ThermalBoundaryKind.FIXED_TEMPERATURE:
                value = condition.temperature.base_value
                for node in face:
                    idx = self.index[node]
                    if idx in fixed and abs(fixed[idx] - value) > 1e-9:
                        raise ValueError("Conflicting fixed temperatures meet at a shared node.")
                    fixed[idx] = value
        snapshots = [{"time_s": 0.0, "temperatures_K": dict(zip(self.node_tags, temperatures))}]
        energy_history = []
        time = 0.0
        step_count = 0
        accepted_steps = 0
        rejected_steps = 0
        attempted_steps = 0
        next_output = output_interval if output_interval is not None else None
        time_step_history = []
        error_history = []

        if not adaptive:
            while time < end_time - max(1e-14, end_time * 1e-14):
                dt = min(time_step, end_time - time)
                attempted_steps += 1
                old = list(temperatures)
                candidate, stats = self._advance_step(old, dt, fixed)
                temperatures = candidate
                time += dt
                balance = self._discrete_energy_balance(old, temperatures, dt, fixed)
                energy_history.append({"time_s": time, "stored_enthalpy_J": self._total_enthalpy(temperatures),
                                       **balance, **stats})
                step_count += 1
                accepted_steps += 1
                time_step_history.append(dt)
                should_snapshot = output_interval is None or time >= end_time - max(1e-14, end_time * 1e-14)
                if next_output is not None and time >= next_output - max(1e-14, end_time * 1e-14):
                    should_snapshot = True
                    while next_output <= time + max(1e-14, end_time * 1e-14):
                        next_output += output_interval
                if should_snapshot:
                    snapshots.append({"time_s": time, "temperatures_K": dict(zip(self.node_tags, temperatures))})
        else:
            dt_next = time_step
            consecutive_rejections = 0
            eps_time = max(1e-14, end_time * 1e-14)
            while time < end_time - eps_time:
                if attempted_steps >= maximum_steps:
                    raise RuntimeError("Adaptive thermal solver exceeded maximum_steps.")
                dt = min(dt_next, maximum_time_step, end_time - time)
                if dt < minimum_time_step and end_time - time > minimum_time_step + eps_time:
                    dt = minimum_time_step
                old = list(temperatures)
                attempted_steps += 1
                trial_failure = None
                try:
                    full, _ = self._advance_step(old, dt, fixed)
                    half, first_stats = self._advance_step(old, 0.5 * dt, fixed)
                    two_half, second_stats = self._advance_step(half, 0.5 * dt, fixed)
                    scales = [absolute_temperature_tolerance +
                              relative_temperature_tolerance * max(abs(old[i]), abs(two_half[i]))
                              for i in range(len(old))]
                    if any(scale <= 0.0 for scale in scales):
                        raise ValueError("Adaptive error scale is zero.")
                    error_norm = max(
                        abs(two_half[i] - full[i]) / scales[i]
                        for i in range(len(old)))
                except RuntimeError as exc:
                    trial_failure = str(exc)
                    error_norm = float("inf")
                if not math.isfinite(error_norm) or error_norm > 1.0:
                    rejected_steps += 1
                    consecutive_rejections += 1
                    if consecutive_rejections > maximum_rejections:
                        raise RuntimeError("Adaptive thermal solver exceeded maximum_rejections; last error: "
                                           + (trial_failure or "time-discretization error {:.6g}".format(error_norm)))
                    if dt <= minimum_time_step * (1.0 + 1e-12):
                        raise RuntimeError("Adaptive thermal solver cannot satisfy tolerance at minimum_time_step; "
                                           + (trial_failure or "estimated error {:.6g}".format(error_norm)))
                    if math.isfinite(error_norm) and error_norm > 0.0:
                        factor = safety_factor * error_norm ** (-0.5)
                    else:
                        factor = minimum_shrink
                    factor = min(0.8, max(minimum_shrink, factor))
                    dt_next = max(minimum_time_step, dt * factor)
                    error_history.append({"time_s": time, "trial_time_step_s": dt,
                                          "error_norm": error_norm, "accepted": False,
                                          "failure": trial_failure})
                    continue

                consecutive_rejections = 0
                previous = old
                midpoint_time = time + 0.5 * dt
                for substep_state, substep_stats, substep_dt, substep_time in (
                        (half, first_stats, 0.5 * dt, midpoint_time),
                        (two_half, second_stats, 0.5 * dt, time + dt)):
                    balance = self._discrete_energy_balance(previous, substep_state, substep_dt, fixed)
                    energy_history.append({"time_s": substep_time,
                                           "stored_enthalpy_J": self._total_enthalpy(substep_state),
                                           **balance, **substep_stats,
                                           "adaptive_macro_step": accepted_steps + 1})
                    previous = substep_state
                temperatures = two_half
                old_time = time
                time += dt
                accepted_steps += 1
                step_count += 2
                time_step_history.append(dt)
                error_history.append({"time_s": time, "trial_time_step_s": dt,
                                      "error_norm": error_norm, "accepted": True})
                if next_output is None:
                    snapshots.append({"time_s": time,
                                      "temperatures_K": dict(zip(self.node_tags, temperatures))})
                else:
                    while next_output <= time + eps_time:
                        midpoint = old_time + 0.5 * dt
                        if next_output <= midpoint + eps_time:
                            fraction = min(1.0, max(0.0, (next_output - old_time) / (0.5 * dt)))
                            left_state, right_state = old, half
                        else:
                            fraction = min(1.0, max(0.0, (next_output - midpoint) / (0.5 * dt)))
                            left_state, right_state = half, temperatures
                        interpolated = [left_state[i] + fraction * (right_state[i] - left_state[i])
                                        for i in range(len(old))]
                        snapshots.append({"time_s": next_output,
                                          "temperatures_K": dict(zip(self.node_tags, interpolated)),
                                          "interpolated_between_accepted_steps": fraction < 1.0 - 1e-12})
                        next_output += output_interval
                if time >= end_time - eps_time:
                    if not snapshots or abs(snapshots[-1]["time_s"] - end_time) > eps_time:
                        snapshots.append({"time_s": end_time,
                                          "temperatures_K": dict(zip(self.node_tags, temperatures))})
                if error_norm <= 1e-16:
                    factor = maximum_growth
                else:
                    factor = safety_factor * error_norm ** (-0.5)
                factor = min(maximum_growth, max(minimum_shrink, factor))
                dt_next = min(maximum_time_step, max(minimum_time_step, dt * factor))

        return {"status": "computed_unvalidated",
                "solver": "implicit_multimaterial_enthalpy_picard_pcg_linear_tet_v1",
                "material_mode": "elementwise" if self.element_material_input is not None else "homogeneous",
                "contact_interface_count": (
                    len({item["name"] for item in self.contact_interfaces if item["name"]})
                    + sum(1 for item in self.contact_interfaces if not item["name"])) ,
                "contact_face_pair_count": len(self.contact_interfaces),
                "contact_conductance_models": [
                    interface["conductance_model"].provenance_summary()
                    for interface in self.contact_interfaces
                    if interface["conductance_model"] is not None],
                "material_count": len({(v["density"], id(v["enthalpy_model"]),
                                        id(v["conductivity_model"]))
                                       for v in self.element_materials.values()}),
                "element_materials": {tag: {"density_kg_m3": value["density"],
                    "enthalpy_model_id": getattr(value["enthalpy_model"], "material_id", None),
                    "conductivity_model_id": getattr(value["conductivity_model"], "material_id", None)}
                    for tag, value in self.element_materials.items()},
                "coordinate_unit_input": self.coordinate_unit, "coordinate_unit_internal": "m",
                "time_steps": step_count, "accepted_steps": accepted_steps,
                "rejected_steps": rejected_steps, "attempted_steps": attempted_steps,
                "adaptive_time_stepping": adaptive,
                "adaptive_error_norm": "maximum_scaled_nodal_temperature_difference" if adaptive else None,
                "adaptive_controller": "bounded_safety_factor_inverse_square_root" if adaptive else None,
                "adaptive_minimum_time_step_s": minimum_time_step if adaptive else None,
                "adaptive_maximum_time_step_s": maximum_time_step if adaptive else None,
                "time_step_history_s": time_step_history,
                "time_error_history": error_history,
                "snapshots": snapshots, "energy_balance": energy_history,
                "unassigned_boundary_face_count": len(self.unassigned_boundary_faces),
                "initial_enthalpy_J": self._total_enthalpy(initial),
                "final_enthalpy_J": self._total_enthalpy(temperatures),
                "final_temperatures_K": dict(zip(self.node_tags, temperatures)),
                "warnings": ["Linear 4-node tetrahedra only.", "Isotropic scalar conductivity only.",
                             "Lumped thermal capacity and backward Euler time integration.",
                             "Adaptive stepping uses the maximum scaled nodal temperature difference between one full step and two half steps; requested output times are linearly interpolated between accepted states.",
                             "Radiation uses a surface-mean Newton tangent; view factors and participating media are not modeled.",
                             "Finite contact resistance supports constant or provenance-aware temperature-dependent conductance on explicitly paired coincident triangular faces with duplicated nodes; nonconforming contact meshes are unsupported.",
                             "No latent phase kinetics.",
                             "Unassigned external faces use the natural zero-flux (adiabatic) condition.",
                             "Boundary energy balance is a diagnostic; validation against analytical and experimental cases is required."]}
