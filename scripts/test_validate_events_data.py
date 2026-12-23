import unittest

from validate_events_data import validate_events


def sample_events(uncategorised=0, various=0, total=300):
    events = []
    for index in range(total):
        genre = "Indie"
        if index < uncategorised:
            genre = "Uncategorised"
        elif index < uncategorised + various:
            genre = "Various"
        events.append({
            "name": f"Event {index}",
            "date": "2027-01-01",
            "venue": f"Venue {index}",
            "url": f"https://example.com/event/{index}",
            "genres": [genre],
            "tickets": "Not announced",
        })
    return events


class EventDataQualityGateTests(unittest.TestCase):
    def test_uncategorised_rate_at_ten_percent_is_allowed(self):
        errors = validate_events(sample_events(uncategorised=30))
        self.assertFalse(any("Uncategorised genre rate" in error for error in errors))

    def test_uncategorised_rate_above_ten_percent_fails(self):
        errors = validate_events(sample_events(uncategorised=31))
        self.assertTrue(any("Uncategorised genre rate" in error for error in errors))

    def test_various_rate_at_fifteen_percent_is_allowed(self):
        errors = validate_events(sample_events(various=45))
        self.assertFalse(any("Various genre rate" in error for error in errors))

    def test_various_rate_above_fifteen_percent_fails(self):
        errors = validate_events(sample_events(various=46))
        self.assertTrue(any("Various genre rate" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
