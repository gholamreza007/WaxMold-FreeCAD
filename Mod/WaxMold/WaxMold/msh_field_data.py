"""MSH 2.x/4.x ASCII NodeData, ElementData and ElementNodeData contracts.

The module deliberately does not interpolate field values. A caller must
provide values for every newly created node/element through an explicit
transfer provider; retained values are copied by their original tags.
ElementNodeData values are stored as ordered per-element local-node vectors.
"""
from dataclasses import dataclass
import math
import os
import json
import shlex

_SUPPORTED = ("NodeData", "ElementData", "ElementNodeData")

@dataclass(frozen=True)
class MshFieldDataset:
    section: str
    string_tags: tuple
    real_tags: tuple
    integer_tags: tuple
    values: dict

    @property
    def name(self):
        return self.string_tags[0] if self.string_tags else ""

    @property
    def component_count(self):
        return self.integer_tags[1]

    @property
    def dataset_key(self):
        identity = {
            "section": self.section,
            "string_tags": list(self.string_tags),
            "real_tags": list(self.real_tags),
            "integer_identity": list(self.integer_tags[:2]) + list(self.integer_tags[3:]),
        }
        return json.dumps(identity, sort_keys=True, separators=(",", ":"))

    @property
    def time_step_index(self):
        return self.integer_tags[0]

    @property
    def time_value(self):
        return self.real_tags[0] if self.real_tags else None

    def to_dict(self):
        return {
            "section": self.section, "name": self.name,
            "dataset_key": self.dataset_key,
            "time_step_index": self.time_step_index,
            "time_value": self.time_value,
            "string_tags": list(self.string_tags),
            "real_tags": list(self.real_tags),
            "integer_tags": list(self.integer_tags),
            "entry_count": len(self.values),
            "component_count": self.component_count,
        }


def read_msh_field_data(path):
    with open(os.fspath(path), "r", encoding="ascii") as stream:
        lines = stream.read().splitlines()
    datasets = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("$") and not line.startswith("$End"):
            name = line[1:]
            end = "$End" + name
            j = i + 1
            while j < len(lines) and lines[j].strip() != end:
                j += 1
            if j == len(lines):
                raise ValueError("Unterminated MSH section: " + name)
            if name in _SUPPORTED:
                body = lines[i + 1:j]
                cursor = 0
                try:
                    string_count = int(body[cursor]); cursor += 1
                    strings = tuple(shlex.split(v)[0] if shlex.split(v) else "" for v in body[cursor:cursor + string_count]); cursor += string_count
                    real_count = int(body[cursor]); cursor += 1
                    reals = tuple(float(v) for v in body[cursor:cursor + real_count]); cursor += real_count
                    integer_count = int(body[cursor]); cursor += 1
                    integers = tuple(int(v) for v in body[cursor:cursor + integer_count]); cursor += integer_count
                except (ValueError, IndexError):
                    raise ValueError("Malformed " + name + " metadata.")
                if len(integers) < 3:
                    raise ValueError(name + " requires time-step, component-count and entry-count tags.")
                components, count = integers[1], integers[2]
                if components <= 0 or count < 0 or len(body) - cursor != count:
                    raise ValueError("Invalid " + name + " component or entry count.")
                values = {}
                for row in body[cursor:]:
                    fields = row.split()
                    if not fields:
                        raise ValueError("Empty " + name + " data row.")
                    tag = int(fields[0])
                    if name == "ElementNodeData":
                        if len(fields) < 2:
                            raise ValueError("Malformed ElementNodeData entry header.")
                        node_count = int(fields[1])
                        expected = 2 + node_count * components
                        if node_count <= 0 or len(fields) != expected:
                            raise ValueError("Malformed ElementNodeData nodal value count.")
                        raw = tuple(float(v) for v in fields[2:])
                        vector = tuple(tuple(raw[k:k + components])
                                       for k in range(0, len(raw), components))
                        finite_values = (v for item in vector for v in item)
                    else:
                        if len(fields) != components + 1:
                            raise ValueError("Malformed " + name + " data row.")
                        vector = tuple(float(v) for v in fields[1:])
                        finite_values = iter(vector)
                    if tag <= 0 or tag in values or not all(math.isfinite(v) for v in finite_values):
                        raise ValueError("Invalid or duplicate " + name + " field entry.")
                    values[tag] = vector
                if len(values) != count:
                    raise ValueError("MSH field entry count mismatch.")
                datasets.append(MshFieldDataset(name, strings, reals, integers, values))
            i = j
        i += 1
    return tuple(datasets)


def merge_msh_field_data(source_datasets, retained_node_tags, retained_element_tags,
                         inserted_node_values=None, inserted_element_values=None,
                         required_inserted_node_tags=(), required_inserted_element_tags=(),
                         inserted_element_node_values=None,
                         required_inserted_element_node_tags=()):
    """Copy retained data and require explicit values for all inserted entities."""
    inserted_node_values = inserted_node_values or {}
    inserted_element_values = inserted_element_values or {}
    inserted_element_node_values = inserted_element_node_values or {}
    merged = []
    keys = [item.dataset_key for item in source_datasets]
    if len(set(keys)) != len(keys):
        raise ValueError('Duplicate MSH field dataset identity; time-step metadata is ambiguous.')
    name_counts = {}
    for item in source_datasets:
        name_counts[item.name] = name_counts.get(item.name, 0) + 1

    def values_for(mapping, dataset, association):
        mapping = mapping or {}
        if dataset.dataset_key in mapping:
            return mapping[dataset.dataset_key]
        if name_counts[dataset.name] == 1 and dataset.name in mapping:
            return mapping[dataset.name]
        raise ValueError(
            "Missing explicit {} field transfer for dataset key {}.".format(
                association, dataset.dataset_key))

    for dataset in source_datasets:
        if dataset.section == "NodeData":
            retained = set(int(v) for v in retained_node_tags)
            inserted_map = values_for(inserted_node_values, dataset, 'node')
            association = "node"
        elif dataset.section == "ElementNodeData":
            retained = set(int(v) for v in retained_element_tags)
            inserted_map = values_for(inserted_element_node_values, dataset, "element-node")
            association = "element-node"
        elif dataset.section == "ElementData":
            retained = set(int(v) for v in retained_element_tags)
            inserted_map = values_for(inserted_element_values, dataset, 'element')
            association = "element"
        else:
            raise NotImplementedError("Unsupported MSH field association.")
        values = {tag: vector for tag, vector in dataset.values.items() if tag in retained}
        required = set(int(v) for v in (
            required_inserted_node_tags if association == "node"
            else required_inserted_element_node_tags if association == "element-node"
            else required_inserted_element_tags))
        supplied = {int(v) for v in inserted_map}
        if supplied != required:
            raise ValueError("Transferred {} tags for {!r} do not exactly cover newly created entities.".format(association, dataset.name))
        for raw_tag, raw_vector in inserted_map.items():
            tag = int(raw_tag)
            if association == "element-node":
                vector = tuple(tuple(float(v) for v in row) for row in raw_vector)
                valid = bool(vector) and all(
                    len(row) == dataset.component_count and all(math.isfinite(v) for v in row)
                    for row in vector)
            else:
                vector = tuple(float(v) for v in raw_vector)
                valid = len(vector) == dataset.component_count and all(math.isfinite(v) for v in vector)
            if tag <= 0 or not valid:
                raise ValueError("Invalid transferred {} field value for {!r}.".format(association, dataset.name))
            if tag in values:
                raise ValueError("Transferred field tag collides with retained data.")
            values[tag] = vector
        if not values:
            raise ValueError("Merged field dataset {!r} would be empty.".format(dataset.name))
        merged.append(MshFieldDataset(dataset.section, dataset.string_tags,
                                      dataset.real_tags,
                                      ((dataset.integer_tags[0], dataset.component_count, len(values))
                                       + tuple(dataset.integer_tags[3:])),
                                      values))
    return tuple(merged)


def validate_element_node_data_connectivity(datasets, element_connectivity):
    """Require every ElementNodeData entry to match its element's local node count."""
    connectivity = {int(tag): tuple(nodes) for tag, nodes in element_connectivity.items()}
    for dataset in datasets:
        if dataset.section != "ElementNodeData":
            continue
        for element_tag, nodal_values in dataset.values.items():
            if element_tag not in connectivity:
                raise ValueError("ElementNodeData references an element outside the supplied connectivity manifest.")
            if len(nodal_values) != len(connectivity[element_tag]):
                raise ValueError("ElementNodeData local-node count does not match element connectivity.")
    return True

def replace_msh_field_sections(path, datasets):
    """Replace supported MSH field sections with validated merged data."""
    path = os.fspath(path)
    with open(path, "r", encoding="ascii") as stream:
        lines = stream.read().splitlines()
    output = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("$") and not line.startswith("$End"):
            name = line[1:]
            j = i + 1
            while j < len(lines) and lines[j].strip() != "$End" + name:
                j += 1
            if j == len(lines):
                raise ValueError("Unterminated MSH section: " + name)
            if name not in _SUPPORTED:
                output.extend(lines[i:j + 1])
            i = j + 1
        else:
            output.append(lines[i])
            i += 1
    for dataset in datasets:
        output.extend(["$" + dataset.section, str(len(dataset.string_tags))])
        output.extend(json.dumps(v) for v in dataset.string_tags)
        output.append(str(len(dataset.real_tags)))
        output.extend("{:.17g}".format(v) for v in dataset.real_tags)
        output.append(str(len(dataset.integer_tags)))
        output.extend(str(v) for v in dataset.integer_tags)
        for tag, vector in sorted(dataset.values.items()):
            if dataset.section == "ElementNodeData":
                flattened = [value for node_vector in vector for value in node_vector]
                output.append("{} {} {}".format(
                    tag, len(vector), " ".join("{:.17g}".format(v) for v in flattened)))
            else:
                output.append("{} {}".format(tag, " ".join("{:.17g}".format(v) for v in vector)))
        output.append("$End" + dataset.section)
    temporary = path + ".fielddata.tmp"
    with open(temporary, "x", encoding="ascii", newline="\n") as stream:
        stream.write("\n".join(output) + "\n")
    os.replace(temporary, path)

