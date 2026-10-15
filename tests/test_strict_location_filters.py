import unittest
from web_app import (
    check_job_matches_locations,
    parse_search_location,
    resolve_target_city_root,
    resolve_target_country_iso
)

class TestStrictLocationFilters(unittest.TestCase):
    def test_city_strict_filtering(self):
        # When Riyadh is selected, only Riyadh matches; Dammam and country-only must NOT match
        self.assertTrue(check_job_matches_locations("Riyadh, Saudi Arabia", "onsite", ["Riyadh"]))
        self.assertTrue(check_job_matches_locations("الرياض، المملكة العربية السعودية", "onsite", ["Riyadh"]))
        self.assertTrue(check_job_matches_locations("الرياض", "onsite", ["الرياض"]))
        self.assertTrue(check_job_matches_locations("Riyadh, SA", "onsite", ["الرياض"]))
        
        # Out-of-city jobs must be strictly excluded
        self.assertFalse(check_job_matches_locations("Dammam, Saudi Arabia", "onsite", ["Riyadh"]))
        self.assertFalse(check_job_matches_locations("Jeddah, Saudi Arabia", "onsite", ["Riyadh"]))
        self.assertFalse(check_job_matches_locations("Saudi Arabia", "onsite", ["Riyadh"]))
        self.assertFalse(check_job_matches_locations("Cairo, Egypt", "onsite", ["Riyadh"]))

    def test_multi_city_selection(self):
        # When Riyadh and Dammam are both selected, both must match, but Jeddah must fail
        selected = ["Riyadh", "Dammam"]
        self.assertTrue(check_job_matches_locations("Riyadh, Saudi Arabia", "onsite", selected))
        self.assertTrue(check_job_matches_locations("الدمام، السعودية", "onsite", selected))
        self.assertFalse(check_job_matches_locations("Jeddah, Saudi Arabia", "onsite", selected))
        self.assertFalse(check_job_matches_locations("Khobar, Saudi Arabia", "onsite", selected))

    def test_country_level_selection(self):
        # When Saudi Arabia is selected, any Saudi city must match, but non-Saudi fails
        self.assertTrue(check_job_matches_locations("Riyadh, Saudi Arabia", "onsite", ["Saudi Arabia"]))
        self.assertTrue(check_job_matches_locations("Jeddah, SA", "onsite", ["Saudi Arabia"]))
        self.assertTrue(check_job_matches_locations("Dammam", "onsite", ["السعودية"]))
        self.assertFalse(check_job_matches_locations("Dubai, UAE", "onsite", ["Saudi Arabia"]))
        self.assertFalse(check_job_matches_locations("Cairo, Egypt", "onsite", ["Saudi Arabia"]))

    def test_remote_filtering(self):
        # When Remote is selected
        self.assertTrue(check_job_matches_locations("Remote / Worldwide", "remote", ["Remote"]))
        self.assertTrue(check_job_matches_locations("Worldwide", "remote", ["عن بُعد"]))
        self.assertTrue(check_job_matches_locations("Anywhere", "remote", ["Remote"]))
        self.assertFalse(check_job_matches_locations("Riyadh, Saudi Arabia", "onsite", ["Remote"]))

    def test_combo_city_and_remote(self):
        # When user selects both Riyadh and Remote
        selected = ["Riyadh", "Remote"]
        self.assertTrue(check_job_matches_locations("Riyadh, Saudi Arabia", "onsite", selected))
        self.assertTrue(check_job_matches_locations("Anywhere", "remote", selected))
        self.assertFalse(check_job_matches_locations("Jeddah, Saudi Arabia", "onsite", selected))
        self.assertFalse(check_job_matches_locations("London, UK", "onsite", selected))

    def test_parse_search_location(self):
        iso, city, rem, is_pure_rem = parse_search_location("Riyadh")
        self.assertEqual(iso, "sa")
        self.assertEqual(city, "Riyadh")
        self.assertFalse(is_pure_rem)

        iso, city, rem, is_pure_rem = parse_search_location("عن بعد")
        self.assertTrue(is_pure_rem)
        self.assertEqual(rem, "remote")

if __name__ == "__main__":
    unittest.main()

