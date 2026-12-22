"""Tests for versioned feed-network filling requests."""
import json
import os
import sys
import unittest

MODULE_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "Mod", "WaxMold"))
if MODULE_DIR not in sys.path:
    sys.path.insert(0, MODULE_DIR)

from WaxMold.units import Quantity
from WaxMold.engineering_data import DataStatus
from WaxMold.feed_network import FeedCrossSection, FeedNetwork, FeedNode, FeedSegment
from WaxMold.wax_rheology import RheologyPoint, WaxRheologyModel, RheologyModelType
from WaxMold.feed_filling_request import FeedFillingControls, FeedNetworkFillingRequest
from WaxMold.gas_venting import VentDuct, VentPath
from WaxMold.gas_vent_network import GasVentNode, GasVentEdge, GasVentNetwork


def fixtures():
    a = FeedNode("Inlet", (0, 0, 0), node_id="A")
    b = FeedNode("Vent", (0, 0, 100), node_id="B")
    section = FeedCrossSection("circular", {"diameter": Quantity(10, "mm")})
    segment = FeedSegment("Sprue", "sprue", "A", "B",
                          [(0, 0, 0), (0, 0, 100)], [section])
    network = FeedNetwork("Request network", [a, b], [segment])
    rheology = WaxRheologyModel(
        "Wax", "wax-01", RheologyModelType.NEWTONIAN_TEMPERATURE_CURVE,
        [
            RheologyPoint(Quantity(40, "degC"), Quantity(1, "Pa.s"),
                          "Measured rheometer", DataStatus.MEASURED),
            RheologyPoint(Quantity(80, "degC"), Quantity(1, "Pa.s"),
                          "Measured rheometer", DataStatus.MEASURED),
        ])
    request = FeedNetworkFillingRequest(
        "Fill study", network.network_id, network.revision,
        "wax-01", rheology.model_id, rheology.revision,
        Quantity(900, "kg/m3"),
        {segment.segment_id: Quantity(60, "degC")},
        {"A": Quantity(100, "Pa")}, {"B": Quantity(0, "Pa")},
        process_recipe_id="recipe-01",
    )
    return network, rheology, segment, request


class FeedFillingRequestTests(unittest.TestCase):
    def test_request_json_round_trip(self):
        network, rheology, segment, original = fixtures()
        restored = FeedNetworkFillingRequest.from_json(original.to_json())
        self.assertEqual(restored.request_id, original.request_id)
        self.assertEqual(restored.feed_network_revision, network.revision)
        self.assertEqual(restored.segment_temperatures[segment.segment_id].to("degC").value,
                         60.0)
        self.assertEqual(restored.controls.maximum_time_step.to("s").value, 0.05)
        json.dumps(restored.to_dict(), allow_nan=False)

    def test_request_executes_and_carries_exact_revision_links(self):
        network, rheology, segment, request = fixtures()
        result = request.execute(network, rheology)
        self.assertEqual(result.status, "screening_estimate")
        self.assertAlmostEqual(result.segment_fill_fractions[segment.segment_id], 1.0)
        self.assertEqual(result.provenance["feed_network"]["network_id"],
                         network.network_id)
        self.assertEqual(result.provenance["rheology_model"]["model_id"],
                         rheology.model_id)

    def test_finite_vent_request_round_trip_and_execution(self):
        network, rheology, segment, request = fixtures()
        path = VentPath("vent-" + segment.segment_id, (
            VentDuct(Quantity(1, "mm"), Quantity(5, "mm")),))
        request.vent_paths_by_front = {segment.segment_id: (path,)}
        request.gas_dynamic_viscosity = Quantity(1.8e-5, "Pa.s")
        request.gas_temperature = Quantity(293.15, "K")
        request.gas_specific_gas_constant = 287.05
        request.gas_outlet_absolute_pressure = Quantity(101325, "Pa")
        request.__post_init__()
        restored = FeedNetworkFillingRequest.from_json(request.to_json())
        self.assertEqual(
            restored.vent_paths_by_front[segment.segment_id][0].path_id,
            path.path_id)
        result = restored.execute(network, rheology)
        self.assertGreater(result.front_gas_pressures_Pa[segment.segment_id], 0)
        self.assertGreater(result.gas_coupling_iterations, 0)

    def test_shared_gas_network_request_round_trip_and_execution(self):
        network, rheology, segment, request = fixtures()
        gas_network = GasVentNetwork(
            "Request shared vent",
            [GasVentNode("F"), GasVentNode("O")],
            [GasVentEdge("FO", "F", "O", VentDuct(
                Quantity(1, "mm"), Quantity(5, "mm")))], ["O"])
        request.shared_gas_vent_network = gas_network
        request.front_gas_node_by_segment = {segment.segment_id: "F"}
        request.gas_dynamic_viscosity = Quantity(1.8e-5, "Pa.s")
        request.gas_temperature = Quantity(293.15, "K")
        request.gas_specific_gas_constant = 287.05
        request.gas_outlet_absolute_pressure = Quantity(101325, "Pa")
        request.__post_init__()
        restored = FeedNetworkFillingRequest.from_json(request.to_json())
        self.assertEqual(
            restored.shared_gas_vent_network.network_id, gas_network.network_id)
        result = restored.execute(network, rheology)
        self.assertIn(
            "node_absolute_pressures_Pa",
            result.shared_gas_network_diagnostics)

    def test_stale_network_or_rheology_revision_rejected(self):
        network, rheology, segment, request = fixtures()
        network.revision += 1
        with self.assertRaisesRegex(ValueError, "revision is stale"):
            request.execute(network, rheology)
        network.revision -= 1
        rheology.revision += 1
        with self.assertRaisesRegex(ValueError, "revision is stale"):
            request.execute(network, rheology)

    def test_incomplete_temperature_map_and_identity_mismatch_rejected(self):
        network, rheology, segment, request = fixtures()
        request.segment_temperatures = {}
        with self.assertRaisesRegex(ValueError, "temperature map"):
            request.execute(network, rheology)
        request.segment_temperatures = {segment.segment_id: Quantity(60, "degC")}
        other, _, _, _ = fixtures()
        with self.assertRaisesRegex(ValueError, "identity"):
            request.execute(other, rheology)

    def test_invalid_controls_and_boundary_maps_rejected(self):
        with self.assertRaisesRegex(ValueError, "maximum_fraction_increment"):
            FeedFillingControls(maximum_fraction_increment=0)
        with self.assertRaisesRegex(ValueError, "Minimum time step"):
            FeedFillingControls(Quantity(1, "s"), Quantity(2, "s"))
        network, rheology, segment, request = fixtures()
        request.vent_pressures = {"A": Quantity(0, "Pa")}
        with self.assertRaisesRegex(ValueError, "disjoint"):
            request.__post_init__()

    def test_sealed_gas_compression_request_round_trip_and_execution(self):
        network, rheology, segment, request = fixtures()
        request.gas_compartment_compression = True
        request.gas_temperature = Quantity(293.15, "K")
        request.gas_specific_gas_constant = 287.05
        request.gas_outlet_absolute_pressure = Quantity(101325, "Pa")
        request.controls = FeedFillingControls(
            maximum_gas_volume_fraction_change=0.025)
        restored = FeedNetworkFillingRequest.from_json(request.to_json())
        self.assertTrue(restored.gas_compartment_compression)
        self.assertAlmostEqual(
            restored.controls.maximum_gas_volume_fraction_change, 0.025)
        result = restored.execute(network, rheology)
        self.assertEqual(result.segment_fill_fractions[segment.segment_id], 1.0)
        self.assertGreater(result.gas_compartment_state["step_index"], 1)
        self.assertAlmostEqual(result.gas_compartment_state["total_gas_mass_kg"], 0.0,
                               delta=1e-15)

    def test_initial_trapped_pressures_require_compression_mode(self):
        network, rheology, segment, request = fixtures()
        request.trapped_gas_initial_pressures = {
            "pocket-1": Quantity(120000, "Pa")}
        with self.assertRaisesRegex(ValueError, "require sealed gas compression"):
            request.__post_init__()

    def test_schema_and_apparent_viscosity_model_supported(self):
        with self.assertRaisesRegex(ValueError, "schema version"):
            FeedNetworkFillingRequest.from_dict({"schema_version": 9})
        network, _, segment, request = fixtures()
        rheology = WaxRheologyModel(
            "Wax surface", "wax-01",
            RheologyModelType.APPARENT_VISCOSITY_SURFACE,
            [
                RheologyPoint(Quantity(40, "degC"), Quantity(1.0, "Pa.s"),
                              "Measured rheometer", DataStatus.MEASURED,
                              Quantity(1, "1/s")),
                RheologyPoint(Quantity(40, "degC"), Quantity(0.5, "Pa.s"),
                              "Measured rheometer", DataStatus.MEASURED,
                              Quantity(1000000, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(0.8, "Pa.s"),
                              "Measured rheometer", DataStatus.MEASURED,
                              Quantity(1, "1/s")),
                RheologyPoint(Quantity(80, "degC"), Quantity(0.4, "Pa.s"),
                              "Measured rheometer", DataStatus.MEASURED,
                              Quantity(1000000, "1/s")),
            ])
        request.inlet_pressures = {"A": Quantity(100, "Pa")}
        request.rheology_model_id = rheology.model_id
        request.rheology_model_revision = rheology.revision
        result = request.execute(network, rheology)
        self.assertGreater(result.rheology_coupling_iterations, 0)
        self.assertGreater(result.segment_viscosities_Pa_s[segment.segment_id], 0.0)


if __name__ == "__main__":
    unittest.main()
