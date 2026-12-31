"""The arithmetic: known amounts in, the exact figures out."""
import unittest

from packages.diet import calc


def food(kcal, protein, fat, carbs, fiber, estimated=True):
    return {"kcal": kcal, "protein_g": protein, "fat_g": fat, "carbs_g": carbs, "fiber_g": fiber,
            "estimated": estimated}


TODAY = [food(155, 12.6, 10.6, 1.1, 0), food(105, 1.3, 0.4, 27, 3.1), food(210, 20, 7, 22, 5)]
YESTERDAY = [food(650, 35, 20, 80, 4)]
RUN, YOGA = {"kcal": 410, "estimated": True}, {"kcal": 140, "estimated": True}


class Calc(unittest.TestCase):
    def test_day_totals_and_split(self):
        totals = calc.totals(TODAY, [RUN])
        self.assertEqual(totals, {"kcal_eaten": 470, "kcal_burned": 410, "kcal_net": 60, "protein_g": 33.9,
                                  "fat_g": 18, "carbs_g": 50.1, "fiber_g": 8.1,
                                  "estimated": {"eaten": True, "burned": True, "net": True}})
        self.assertEqual(str(totals["fat_g"]), "18")
        self.assertEqual(calc.split(totals), {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40,
                                              "protein_kcal": 128, "fat_kcal": 153, "carbs_kcal": 189})

    def test_split_calories_add_up_to_the_calories_eaten(self):
        for eaten, protein, fat, carbs, expected in (
                (650, 35, 20, 80, (142, 183, 325)),      # 142.2, 182.8, 325: rounding each is enough
                (100, 9, 4, 9, (34, 33, 33)),            # three equal thirds: the first takes the rest
                (101, 9, 4, 9, (34, 34, 33)),
                (200, 9, 4, 9, (67, 67, 66)),            # rounding each would give 201
                (89, 0, 0, 27, (0, 0, 89)),
                (0, 1, 1, 1, (0, 0, 0))):
            with self.subTest(eaten=eaten, grams=(protein, fat, carbs)):
                split = calc.split(calc.totals([food(eaten, protein, fat, carbs, 0)], []))
                self.assertEqual(tuple(split[f"{name}_kcal"] for name in ("protein", "fat", "carbs")), expected)

    def test_what_the_calories_are_made_of(self):
        for name, (eaten, *grams), budget, whole, total, expected in (
                ("within the budget", (470, 33.9, 18, 50.1), 2210, "budget", 2210,
                 [("protein", 128, 6), ("fat", 153, 7), ("carbs", 189, 9), ("left", 1740, 79)]),
                ("no budget", (470, 33.9, 18, 50.1), None, "eaten", 470,
                 [("protein", 128, 27), ("fat", 153, 33), ("carbs", 189, 40)]),
                ("exactly the budget", (89, 0, 0, 27), 89, "budget", 89, [("carbs", 89, 100)]),
                ("past the budget", (100, 9, 4, 9), 99, "eaten", 100,
                 [("protein", 34, 34), ("fat", 33, 33), ("carbs", 33, 33)]),
                ("95% explained", (400, 95, 0, 0), None, "eaten", 400, [("protein", 400, 100)]),
                ("less explained", (400, 94.9, 0, 0), None, "eaten", 400, [("protein", 380, 95), ("other", 20, 5)]),
                ("beer", (150, 1.6, 0, 12.6), 200, "budget", 200,
                 [("protein", 7, 4), ("carbs", 50, 25), ("other", 93, 47), ("left", 50, 25)]),
                ("no grams", (150, 0, 0, 0), None, "eaten", 150, [("other", 150, 100)]),
                ("nothing eaten", (0, 0, 0, 0), 1800, "budget", 1800, [("left", 1800, 100)]),
                ("nothing at all", (0, 0, 0, 0), None, "eaten", 0, [])):
            with self.subTest(name):
                answer = calc.calories(calc.totals([food(eaten, *grams, 0)], []), budget)
                self.assertEqual((answer["whole"], answer["total"]), (whole, total))
                self.assertEqual([tuple(part.values()) for part in answer["slices"]], expected)
                self.assertEqual(sum(part["kcal"] for part in answer["slices"]), total)

    def test_energy(self):
        for name, sums, resting, ate, burned, net in (
                ("negative", (1306, 399), 1730, True, 2129, -823),
                ("positive", (2500, 0), 1730, True, 1730, 770),
                ("zero", (2129, 399), 1730, True, 2129, 0),
                ("food without exercise", (470, 0), 1700, True, 1700, -1230),
                ("exercise without food", (0, 399), 1730, False, 2129, None),
                ("water", (0, 0), 1730, True, 1730, -1730),
                ("no resting burn", (1306, 399), None, True, None, None)):
            with self.subTest(name):
                self.assertEqual(calc.energy({"kcal_eaten": sums[0], "kcal_burned": sums[1]}, resting, ate),
                                 {"exercise": sums[1], "burned": burned, "net": net})

    def test_net_average_counts_only_days_with_a_net(self):
        for nets, average, days in (([-823, None, 120, None], -352, 2), ([100, 101], 101, 2), ([0], 0, 1), ([None], None, 0),
                                    ([], None, 0)):
            with self.subTest(nets=nets):
                self.assertEqual(calc.net_average(nets), {"net_average": average, "net_days": days})

    def test_averages_round_halves_up(self):
        sums = calc.totals(TODAY + YESTERDAY, [RUN, YOGA])
        self.assertEqual({key: sums[key] for key in ("kcal_eaten", "kcal_burned", *calc.NUTRIENTS)},
                         {"kcal_eaten": 1120, "kcal_burned": 550, "protein_g": 68.9, "fat_g": 38, "carbs_g": 130.1,
                          "fiber_g": 12.1})
        self.assertEqual(calc.averages(sums, 2), {"kcal_eaten": 560, "kcal_burned": 275, "protein_g": 34.5,
                                                  "fat_g": 19, "carbs_g": 65.1, "fiber_g": 6.1})
        self.assertEqual(calc.averages({**sums, "kcal_eaten": 2469}, 2)["kcal_eaten"], 1235)

    def test_nothing_recorded(self):
        totals = calc.totals([], [])
        self.assertEqual(totals["estimated"], {"eaten": False, "burned": False, "net": False})
        self.assertIsNone(calc.split(totals))
        self.assertIsNone(calc.averages(totals, 0))

    def test_a_day_against_a_budget(self):
        for name, arguments, budget, pct, left, over in (
                ("under", (1800, 1306, 399), 2199, 59, 893, 0),
                ("inside the extra", (1206, 1306, 399), 1605, 81, 299, 0),
                ("past the budget", (1206, 1705, 399), 1605, 106, 0, 100),
                ("at the budget", (1206, 1605, 399), 1605, 100, 0, 0),
                ("nothing eaten", (30, 0), 30, 0, 30, 0),
                ("grams", (120, 64.5), 120, 54, 55.5, 0),
                ("a gram over", (10, 38.9), 10, 389, 0, 28.9),
                ("half a percent", (200, 1), 200, 1, 199, 0)):
            with self.subTest(name):
                row = calc.against(*arguments)
                self.assertEqual(row, {"target": arguments[0], "eaten": arguments[1], "extra": (*arguments, 0)[2],
                                       "budget": budget, "pct": pct, "left": left, "over": over})
                self.assertNotIn(".0", str(row))

    def test_estimate_flags(self):
        stated = food(210, 20, 7, 22, 5, estimated=False)
        cases = [([stated], [], (False, False, False)), ([stated, TODAY[0]], [], (True, False, True)),
                 ([stated], [RUN], (False, True, True))]
        for eaten, burned, flags in cases:
            with self.subTest(flags=flags):
                self.assertEqual(tuple(calc.totals(eaten, burned)["estimated"].values()), flags)

    def test_masses_convert_between_units(self):
        self.assertEqual(calc.mass(180, "lb", "kg"), 81.6)
        self.assertEqual(str(calc.mass(82.1, "kg", "lb")), "181")
        self.assertEqual(calc.mass(82.45, "kg", "kg"), 82.5)

    def test_change(self):
        self.assertEqual(calc.change(82.9, 82.4), -0.5)
        self.assertEqual(str(calc.change(82.4, 82.4)), "0")
        self.assertIsNone(calc.change(None, 82.4))


if __name__ == "__main__":
    unittest.main()
