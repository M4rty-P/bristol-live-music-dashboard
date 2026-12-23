import unittest

from refresh_events import (
    classify_event_genres,
    genres_from_description,
    ticket_details_from_description,
)


class TicketClassificationTests(unittest.TestCase):
    def test_explicit_free_entry(self):
        self.assertEqual(ticket_details_from_description("Free entry!"), "Free")

    def test_explicit_price_and_booking_fee(self):
        self.assertEqual(
            ticket_details_from_description("Advance tickets £7 + 60p booking fee"),
            "£7 + 60p booking fee",
        )

    def test_unknown_is_not_free(self):
        self.assertEqual(
            ticket_details_from_description("Tickets on sale soon; details TBA"),
            "Not announced",
        )

    def test_pay_what_you_can_is_separate(self):
        self.assertEqual(
            ticket_details_from_description("Pay what you can on the door"),
            "Pay what you can",
        )


class GenreClassificationTests(unittest.TestCase):
    def test_artist_named_jungle_is_not_classified_as_drum_and_bass(self):
        result = classify_event_genres(
            {"name": "Jungle", "artists": ["Jungle"], "sourceGenres": ["Electronic"]},
            {},
        )
        self.assertEqual(result["genres"], ["Electronic"])

    def test_garage_and_jungle_event_is_not_drum_and_bass(self):
        result = classify_event_genres(
            {
                "name": "MERCHANT: instruments over DJs of garage/jungle",
                "artists": ["MERCHANT"],
                "sourceGenres": ["Drum and bass"],
                "eventDescription": (
                    "In the main room, sets going from world garage to jungle "
                    "will feature live trombone, live saxophone and live vocals."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Jungle"])
        self.assertIn("Garage", result["otherGenres"])

    def test_open_mic_with_many_styles_is_various(self):
        result = classify_event_genres(
            {
                "name": "Cypher Space",
                "artists": ["Cypher Space"],
                "sourceGenres": ["Drum and bass"],
                "eventDescription": (
                    "An open mic/live jam hybrid celebrating all forms of vocal "
                    "skills, including hip-hop, RnB, reggae, garage, trap, "
                    "drum and bass, grime and drill."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_mixed_dj_takeover_is_various(self):
        result = classify_event_genres(
            {
                "name": "NYE DJ Takeover",
                "artists": ["DJ Hiphoppapotamus"],
                "sourceGenres": ["Drum and bass"],
                "eventDescription": (
                    "A DJ takeover with tropical, funk and jazz infused beats, "
                    "moving from hip-hop to house, reggae and drum and bass."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_drum_and_bass_bill_keeps_its_primary_genre(self):
        result = classify_event_genres(
            {
                "name": "Slippin - Hugh Hardie, Submarine, Astralis",
                "artists": ["Hugh Hardie", "Submarine", "Astralis"],
                "sourceGenres": [],
                "eventDescription": (
                    "A drum and bass night with Hospital Records headliner "
                    "Hugh Hardie and guests."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Drum and bass"])

    def test_description_genres_include_jungle_and_garage(self):
        self.assertEqual(
            genres_from_description("World garage and jungle DJs"),
            ["Jungle", "Garage"],
        )


if __name__ == "__main__":
    unittest.main()
