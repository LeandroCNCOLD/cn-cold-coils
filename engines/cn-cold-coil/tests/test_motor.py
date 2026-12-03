import json
import unittest
from copy import deepcopy
from pathlib import Path

from cn_cold_coil.motor import ModelError, coil_conductance, fan_operating_point, simulate, simulate_grid

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "examples/maquina-teste.json").read_text(encoding="utf-8"))


class MotorTests(unittest.TestCase):
    def test_geometry_ua_increases_with_net_fin_area(self):
        geometry = {
            "active_tubes": 48, "tube_length_m": 1.0, "tube_outer_m": 0.00952,
            "tube_inner_m": 0.0085, "fin_thickness_m": 0.00012, "fin_pitch_m": 0.005,
            "fin_half_span_m": 0.008, "net_fin_area_m2": 20,
            "fin_conductivity_w_mk": 205, "tube_conductivity_w_mk": 385,
            "air_film_w_m2k": 35, "refrigerant_film_w_m2k": 1200,
        }
        small_ua = coil_conductance({"geometry": geometry})
        large_ua = coil_conductance({"geometry": {**geometry, "net_fin_area_m2": 25}})
        self.assertGreater(large_ua, small_ua)
        self.assertGreater(small_ua, 0)

    def test_cycle_closes_energy_and_does_not_invent_current(self):
        result = simulate(CONFIG, -18, 35)
        self.assertEqual(result["status"], "converged")
        self.assertLess(result["ua_log_residual"], 0.005)
        self.assertAlmostEqual(
            result["condenser"]["capacity_w"] - result["evaporator"]["capacity_w"],
            result["cycle_refrigerant_heat_from_compressor_w"], places=7,
        )
        self.assertNotIn("current_a", result["compressor"])
        self.assertGreater(result["discharge_saturation_pa"], result["suction_saturation_pa"])
        self.assertGreater(result["equipment_power_w"], result["compressor"]["power_w"])

    def test_grid_keeps_invalid_and_outside_points(self):
        config = deepcopy(CONFIG)
        config["evaporator"]["ua_w_k"] = 0
        conditions = [{"id": 1, "chamber_c": -18, "ambient_c": 65}, {"id": 2, "chamber_c": -18, "ambient_c": 35}]
        points = simulate_grid(config, conditions)
        self.assertEqual([p["id"] for p in points], [1, 2])
        self.assertEqual([p["status"] for p in points], ["outside_domain", "invalid_input"])

    def test_fan_intersection_and_missing_curve(self):
        flow, drop, watts = fan_operating_point(CONFIG["evaporator"])
        self.assertGreater(flow, 1000)
        self.assertLess(flow, 6600)
        self.assertAlmostEqual(drop, 90 * (flow / 4000) ** 2)
        self.assertEqual(watts, 320)
        coil = deepcopy(CONFIG["evaporator"])
        coil["fan"]["curve"] = [[1, 0], [2, 10]]
        with self.assertRaises(ModelError):
            fan_operating_point(coil)


if __name__ == "__main__":
    unittest.main()
