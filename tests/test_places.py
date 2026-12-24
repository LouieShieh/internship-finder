import unittest

from internship_finder.places import where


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


if __name__ == "__main__":
    unittest.main()
