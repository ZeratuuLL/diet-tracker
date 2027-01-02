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
        self.assertEqual(calc.split(totals), {"protein_pct": 27, "fat_pct": 33, "carbs_pct": 40})

    def test_slices_add_up_to_the_calories_eaten(self):
        for eaten, protein, fat, carbs, expected in (
                (650, 35, 20, 80, (142, 183, 325)),      # 142.2, 182.8, 325: rounding each is enough
                (100, 9, 4, 9, (34, 33, 33)),            # three equal thirds: the first takes the rest
                (101, 9, 4, 9, (34, 34, 33)),
                (110, 9, 4, 9, (37, 37, 36)),            # rounding each would give 111
                (89, 0, 0, 27, (0, 0, 89)),
                (0, 1, 1, 1, (0, 0, 0))):
            with self.subTest(eaten=eaten, grams=(protein, fat, carbs)):
                slices = calc.calories(calc.totals([food(eaten, protein, fat, carbs, 0)], []), None, [])["slices"]
                found = {part["name"]: part["kcal"] for part in slices}
                self.assertEqual(tuple(found.get(name, 0) for name in ("protein", "fat", "carbs")), expected)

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
                answer = calc.calories(calc.totals([food(eaten, *grams, 0)], []), budget, [])
                self.assertEqual((answer["whole"], answer["total"]), (whole, total))
                self.assertEqual([tuple(part.values()) for part in answer["slices"]], expected)
                self.assertEqual(sum(part["kcal"] for part in answer["slices"]), total)

    def test_what_alcohol_adds_beyond_its_grams_is_other(self):
        day = [food(500, 25, 20, 55, 0), food(900, 60, 40, 75, 0), food(690, 45, 30, 60, 0)]
        beer, spirit = food(150, 2, 0, 13, 0), food(150, 0, 0, 0, 0)
        for name, eaten, alcohol, budget, expected in (
                ("a beer in a full day", [*day, beer], [beer], 2400, {"protein": 528, "fat": 810, "carbs": 812, "other": 90, "left": 160}),
                ("the same as a drink", [*day, beer], [], 2400, {"protein": 550, "fat": 844, "carbs": 846, "left": 160}),
                ("grams that explain too much", [food(100, 30, 0, 0, 0), spirit], [spirit], None, {"protein": 100, "other": 150}),
                ("food that is not explained either", [food(100, 10, 0, 0, 0), spirit], [spirit], None, {"protein": 40, "other": 210}),
                ("alcohol alone", [spirit], [spirit], None, {"other": 150}),
                ("more grams than calories", [food(100, 0, 0, 30, 0)], [food(100, 0, 0, 30, 0)], None, {"carbs": 100}),
                ("parts of a calorie", [food(155, 1.6, 0, 12.6, 0), food(210, 20, 7, 22, 0)], [food(155, 1.6, 0, 12.6, 0)], None,
                 {"protein": 80, "fat": 59, "carbs": 128, "other": 98})):
            with self.subTest(name):
                answer = calc.calories(calc.totals(eaten, []), budget, alcohol)
                self.assertEqual({part["name"]: part["kcal"] for part in answer["slices"]}, expected)
                self.assertEqual(sum(part["kcal"] for part in answer["slices"]), answer["total"])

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

    def test_compare(self):
        for value, target, rule, *expected in (
                (95.8, 130, "ge", 74, False, 0.7369), (130, 130, "ge", 100, True, 1), (0, 130, "ge", 0, False, 0), (150, 130, "ge", 115, True, 1),
                (52.2, 60, "le", 87, True, 0.13), (60, 60, "le", 100, True, 0), (75, 60, "le", 125, False, 0), (0, 60, "le", 0, True, 1),
                (266.5, 180, "le", 148, False, 0), (266.5, 150, "ge", 178, True, 1), (24.7, 28, "ge", 88, False, 0.8821),
                (179, -400, "le", -45, False, 0), (-20, -400, "le", 5, False, 0.05), (-157, -400, "le", 39, False, 0.3925),
                (-400, -400, "le", 100, True, 1), (-665, -400, "le", 166, True, 1),
                (179, 300, "ge", 60, False, 0.5967), (350, 300, "ge", 117, True, 1), (-100, 300, "ge", -33, False, 0),
                (150, 300, "le", 50, True, 0.5), (400, 300, "le", 133, False, 0), (-200, 300, "le", -67, True, 1),
                (-200, -400, "ge", 50, True, 0.5), (-500, -400, "ge", 125, False, 0), (100, -400, "ge", -25, True, 1),
                (175.6, 180, "eq", 98, True, 0.9756), (198, 180, "eq", 110, True, 0.9), (200, 180, "eq", 111, False, 0.8889),
                (162, 180, "eq", 90, True, 0.9), (113.4, 180, "eq", 63, False, 0.63), (266.5, 180, "eq", 148, False, 0.5194),
                (360, 180, "eq", 200, False, 0), (-430, -400, "eq", 108, True, 0.925), (100, -400, "eq", -25, False, 0),
                (-20, 0, "le", None, True, 1), (0, 0, "le", None, True, 1), (20, 0, "le", None, False, 0),
                (-20, 0, "ge", None, False, 0), (0, 0, "ge", None, True, 1), (20, 0, "ge", None, True, 1)):
            with self.subTest(value=value, target=target, rule=rule):
                self.assertEqual(calc.compare(value, target, rule), dict(zip(("pct", "met", "level"), expected)))

    def test_net_scale(self):
        week = [-157, 179, -20, -665, -616, -159]
        for name, nets, goals, low, high in (
                ("known", week, [-400], -700, 200), ("a goal above", week, [300], -700, 300), ("a far day", [*week, 5610], [-400], -700, 1200),
                ("far is 1000 for small ones", [-100, -4000], [], -1000, 0), ("three times the typical", [-900, -800, 9000], [], -900, 2700),
                ("three times the goal", [100, 9000], [-500], -500, 1500), ("none but a goal", [], [-400], -400, 0),
                ("nothing", [], [], -100, 100), ("only 0", [0], [0], -100, 100), ("whole hundreds", [-700, 200], [], -700, 200)):
            with self.subTest(name):
                self.assertEqual(calc.net_scale(nets, goals), {"low": low, "high": high})


    def test_estimate_flags(self):
        stated = food(210, 20, 7, 22, 5, estimated=False)
        cases = [([stated], [], (False, False, False)), ([stated, TODAY[0]], [], (True, False, True)),
                 ([stated], [RUN], (False, True, True))]
        for eaten, burned, flags in cases:
            with self.subTest(flags=flags):
                self.assertEqual(tuple(calc.totals(eaten, burned)["estimated"].values()), flags)

    def test_masses_are_saved_to_a_gram_and_shown_to_a_tenth(self):
        for value, unit, saved, kg, lb in (
                (180.2, "lb", 81.737, 81.7, 180.2), (180.4, "lb", 81.828, 81.8, 180.4), (39.6, "lb", 17.962, 18, 39.6),
                (133.5, "lb", 60.555, 60.6, 133.5), (82, "kg", 82, 82, 180.8), (82.5, "kg", 82.5, 82.5, 181.9),
                (18.2, "kg", 18.2, 18.2, 40.1), (82.45, "kg", 82.45, 82.5, 181.8)):
            with self.subTest(value=value, unit=unit):
                self.assertEqual(calc.kilograms(value, unit), saved)
                self.assertEqual((calc.mass(saved, "kg"), calc.mass(saved, "lb")), (kg, lb))
        self.assertEqual(str(calc.mass(82.1, "lb")), "181")

    def test_every_tenth_of_a_pound_comes_back(self):
        for tenths in range(1, 7001):
            self.assertEqual(calc.mass(calc.kilograms(tenths / 10, "lb"), "lb"), tenths / 10)

    def test_lengths_convert_to_metric(self):
        for value, unit, into, step, expected in ((3.1, "mi", "km", calc.THOUSANDTH, 4.989), (6, "mi", "km", calc.THOUSANDTH, 9.656),
                                                  (400, "m", "km", calc.THOUSANDTH, 0.4), (100, "yd", "km", calc.THOUSANDTH, 0.091),
                                                  (1500, "ft", "m", calc.WHOLE, 457), (20, "lb", "kg", calc.TENTH, 9.1)):
            with self.subTest(unit=unit):
                self.assertEqual(calc.rounded(calc.converted(value, unit, into), step), expected)

    def test_change(self):
        self.assertEqual(calc.change(82.9, 82.4), -0.5)
        self.assertEqual(str(calc.change(82.4, 82.4)), "0")
        self.assertIsNone(calc.change(None, 82.4))
        for unit, before, after, change in (("kg", 83.8, 82.9, -0.9), ("lb", 184.7, 182.8, -1.9)):   # of the shown numbers
            shown = calc.mass(83.8, unit), calc.mass(82.9, unit)
            self.assertEqual((*shown, calc.change(*shown)), (before, after, change))


if __name__ == "__main__":
    unittest.main()
