import unittest

from internship_finder.places import cities, in_country, shown, where, with_state


class WhereTest(unittest.TestCase):
    def check(self, answer, *places):
        for place in places:
            self.assertEqual(where([place]), answer, place)

    def test_us_places_without_a_state_code(self):
        self.check("us", "NYC", "SF", "LA", "New York City", "San Francisco Bay Area", "Indianapolis",
                   "Bellevue, Washington", "Remote in US", "Texas", "Illinois Remote Work", "Austin TX 78701")

    def test_state_codes(self):
        self.check("us", "Austin, TX", "Remote-MO", "WI Madison", "Vancouver, WA", "Ontario, CA", "Dublin, OH")

    def test_abroad(self):
        self.check("abroad", "Toronto, ON", "London, UK", "Bangalore, IN", "Tbilisi, Georgia", "Vancouver, BC",
                   "Remote in Canada", "CAN-ON-Toronto", "IND-Bangalore", "Boston, UK")

    def test_a_list_counts_if_any_place_is_in_the_us(self):
        self.check("us", "London, New York, Singapore", "Toronto, ON; Seattle, WA")
        self.assertEqual(where(["Toronto, ON", "NYC"]), "us")

    def test_unknown_is_not_abroad(self):
        self.check("unknown", "Remote", "Toronto, Canada +2", "")
        self.assertEqual(where([]), "unknown")

    def test_one_country(self):
        for place in ("Shanghai", "China, Beijing", "Shenzhen, Guangdong, CHN", "Beijing, China"):
            self.assertTrue(in_country([place], "China"), place)
        for place in ("Taipei, Taiwan", "Austin, TX", "Remote", "", "China Grove, TX"):
            self.assertFalse(in_country([place], "China"), place)


class ShownTest(unittest.TestCase):
    def test_each_place_once(self):
        for places, text in (
                (["Waltham, MA", "Waltham, Massachusetts, United States"], "Waltham, MA"),
                (["Wilmington, OH", "Wilmington, Ohio, 45177, United States"], "Wilmington, OH"),
                (["NYC", "New York", "New York, NY", "Toronto, ON, Canada"], "New York, NY; Toronto, ON, Canada"),
                (["Scottsdale, AZ +2", "Scottsdale, AZ, US"], "Scottsdale, AZ"),
                (["Remote", "United States"], "Remote"), (["United States"], "United States"),
                (["Seattle", "Seattle, WA"], "Seattle, WA"), (["Remote in USA"], "Remote in USA"),
                (["E, TX", "B, TX", "D, TX", "A, TX", "C, TX", "F, TX"], "A, TX; B, TX; C, TX; D, TX; +2 more"),
                (["Waltham Office", "Waltham, MA"], "Waltham, MA"), (["Waltham Office"], "Waltham Office"),
                (["Arlington, VA", "USA - Arlington, VA"], "Arlington, VA"),
                (["Menasha, WI", "WI - Menasha"], "Menasha, WI"), (["USA - Illinois - Chicago"], "Chicago, IL"),
                (["Dallas, TX", "Dallas, TX - Headquarters"], "Dallas, TX"),
                (["San Jose - California", "San Jose, CA"], "San Jose, CA"),
                (["Lehi, UT", "Acme - Headquarters", "Acme - Headquarters (Lehi, UT)"], "Lehi, UT"),
                (["Waltham Office (POST)", "Waltham, MA"], "Waltham, MA"), (["Remote - Texas"], "Remote - Texas"),
                (["Irvine, CA Corporate Office (HQ)", "US - VA, Centreville"], "Centreville, VA; Irvine, CA"),
                (["Irving, Texas - United States of America; Franklin, Tennessee - United States"],
                 "Franklin, TN; Irving, TX"),
                (["Headquarters", "Reno, NV"], "Reno, NV"), (["Headquarters"], "Headquarters"),
                ([], ""), ([""], "")):
            self.assertEqual(shown(places), text)

    def test_towns(self):
        self.assertEqual(cities(["Austin, TX", "Austin, Texas, United States", "Reno Office"]), {"austin", "reno"})
        self.assertEqual(cities(["Remote"]), {"remote"})

    def test_the_state_of_an_office(self):
        others = ["Waltham, Massachusetts, United States", "Remote"]
        self.assertEqual(with_state(["Waltham Office"], others), {"Waltham, MA"})
        self.assertEqual(with_state(["Remote", "Reno Office"], others), set())


if __name__ == "__main__":
    unittest.main()
