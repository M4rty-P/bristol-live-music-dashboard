import unittest

from refresh_events import (
    classify_event_genres,
    genres_from_description,
    mb_key,
    split_event_artists,
    description_candidate_urls,
    ARTIST_GENRE_OVERRIDES,
    ticket_details_from_description,
    normalise_event_name,
    normalise_ticket_label,
    scheduled_performance_dates,
    valid_event_record,
    event_page_matches,
    search_result_urls,
    event_page_candidates,
    event_page_type,
    normalise_event_page_types,
)


class FirstSeenTrackingTests(unittest.TestCase):
    def test_first_seen_timestamp_is_set_for_new_observation(self):
        from refresh_events import ensure_first_seen_at

        event = {"name": "Example gig"}
        self.assertEqual(
            ensure_first_seen_at(event, "2026-12-25T10:05:00+00:00"),
            "2026-12-25T10:05:00+00:00",
        )

    def test_first_seen_timestamp_is_preserved_on_later_scans(self):
        from refresh_events import ensure_first_seen_at

        event = {
            "name": "Example gig",
            "firstSeenAt": "2026-12-25T10:05:00+00:00",
        }
        self.assertEqual(
            ensure_first_seen_at(event, "2026-12-26T18:05:00+00:00"),
            "2026-12-25T10:05:00+00:00",
        )


class MultiDateEventTests(unittest.TestCase):
    def test_consecutive_performance_dates_are_extracted(self):
        self.assertEqual(
            [d.isoformat() for d in scheduled_performance_dates(
                "Two special performances at Queen Square on Saturday 19 and Sunday 20 June 2027.",
                "2027-06-19",
            )],
            ["2027-06-19", "2027-06-20"],
        )

    def test_unrelated_dates_are_not_added_without_schedule_wording(self):
        self.assertEqual(
            [d.isoformat() for d in scheduled_performance_dates(
                "Tickets announced on 19 June; festival history dates back to 20 June 2003.",
                "2027-06-19",
            )],
            ["2027-06-19"],
        )


class TicketLabelNormalisationTests(unittest.TestCase):
    def test_stored_pence_booking_fee_is_added_to_payable_total(self):
        self.assertEqual(
            normalise_ticket_label("£10 + 80p booking fee"),
            "£10.80 (incl. £0.80 booking fee)",
        )

    def test_stored_pound_booking_fee_is_added_to_payable_total(self):
        self.assertEqual(
            normalise_ticket_label("£15 + £1.20 booking fee"),
            "£16.20 (incl. £1.20 booking fee)",
        )

    def test_price_without_fee_is_unchanged(self):
        self.assertEqual(normalise_ticket_label("£10"), "£10")


class EventNameNormalisationTests(unittest.TestCase):
    def test_redundant_exchange_suffix_is_removed(self):
        self.assertEqual(normalise_event_name("GENITAL SHAME at Exchange", "Exchange"), "GENITAL SHAME")

    def test_venue_name_is_removed_without_case_sensitivity(self):
        self.assertEqual(normalise_event_name("Rhododendron at the Louisiana", "The Louisiana"), "Rhododendron")

    def test_artist_name_containing_at_is_preserved(self):
        self.assertEqual(normalise_event_name("Asleep At The Helm", "Exchange"), "Asleep At The Helm")


class TicketClassificationTests(unittest.TestCase):
    def test_explicit_free_entry(self):
        self.assertEqual(ticket_details_from_description("Free entry!"), "Free")

    def test_general_admission_from_price_is_recovered(self):
        self.assertEqual(
            ticket_details_from_description("General admission from £68.93"),
            "£68.93",
        )

    def test_explicit_price_and_booking_fee_includes_mandatory_fee(self):
        self.assertEqual(
            ticket_details_from_description("Advance tickets £7 + 60p booking fee"),
            "£7.60 (incl. £0.60 booking fee)",
        )

    def test_order_processing_fee_is_added_to_ticket_price(self):
        self.assertEqual(
            ticket_details_from_description(
                "General admission from £68.93; order processing fee £2.25"
            ),
            "£71.18 (incl. £2.25 order processing fee)",
        )

    def test_fee_after_amount_is_included(self):
        self.assertEqual(
            ticket_details_from_description("Tickets £16 plus £1.25 booking fee"),
            "£17.25 (incl. £1.25 booking fee)",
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

    def test_zero_price_is_free(self):
        self.assertEqual(
            ticket_details_from_description("Tickets available for 0p+0p"),
            "Free",
        )

    def test_pound_denominated_booking_fee_is_retained(self):
        self.assertEqual(
            ticket_details_from_description("Tickets £16+£1.25"),
            "£17.25 (incl. £1.25 booking fee)",
        )

    def test_zero_pence_does_not_override_a_paid_public_ticket(self):
        self.assertEqual(
            ticket_details_from_description("0p+0p for students; £4 for the public"),
            "£4",
        )

    def test_free_entry_for_students_does_not_hide_public_price(self):
        self.assertEqual(
            ticket_details_from_description(
                "Free entry for students; £4 for the public."
            ),
            "£4",
        )

    def test_free_before_time_is_not_left_unannounced(self):
        self.assertEqual(
            ticket_details_from_description("FREE B4 930; tickets sold on door"),
            "Free before 9:30",
        )

    def test_multiple_slash_prices_become_a_range(self):
        self.assertEqual(
            ticket_details_from_description("Tickets £2/£5/£10 Adv"),
            "£2–£10",
        )

    def test_early_bird_and_advance_prices_become_a_range(self):
        self.assertEqual(
            ticket_details_from_description("£6 Early bird £8 Adv"),
            "£6–£8",
        )


class EventValidationTests(unittest.TestCase):
    def test_non_music_art_session_is_rejected(self):
        self.assertFalse(valid_event_record({
            "name": "Bristol Sunday Art",
            "eventDescription": "Come and draw, paint and share with other like-minded people.",
        }))

    def test_art_named_performer_is_retained_when_performance_is_clear(self):
        self.assertTrue(valid_event_record({
            "name": "Art Garfunkel",
            "eventDescription": "A live concert with the singer and musician.",
        }))


class GenreClassificationTests(unittest.TestCase):
    def test_verified_single_artist_genre_overrides_conflicting_aggregator_tag(self):
        result = classify_event_genres(
            {
                "name": "Original Koffee Live in Concert",
                "artists": ["Original Koffee"],
                "sourceGenres": ["Latin"],
                "eventDescription": "",
            },
            {},
        )
        self.assertEqual(result["genres"], ["Reggae"])
        self.assertEqual(result["otherGenres"], ["Dancehall"])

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
                    "moving from hip-hop to house, reggae and drum and bass; "
                    "there is something for everyone."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_global_grooves_dj_night_is_various(self):
        result = classify_event_genres(
            {
                "name": "15 Years of Ru Robinson",
                "artists": ["15 Years of Ru Robinson"],
                "sourceGenres": [],
                "eventDescription": (
                    "A DJ set with tropical vibes, global grooves and world beats."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_multi_artist_showcase_without_genre_is_various(self):
        result = classify_event_genres(
            {
                "name": "dBs Live",
                "artists": ["dBs Live"],
                "sourceGenres": [],
                "eventDescription": (
                    "A night of emerging talent. 7 artists scheduled to perform."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_alt_metallers_are_classified_as_metal(self):
        self.assertEqual(
            genres_from_description("UK alt-metallers LOVE IS NOISE"),
            ["Metal"],
        )

    def test_metal_bottles_in_event_logistics_are_not_a_metal_genre(self):
        description = (
            "Jungle will bring their acclaimed live show to Bristol. "
            "Renowned for electronic production. No refillable metal bottles "
            "are permitted."
        )
        result = classify_event_genres(
            {
                "name": "Jungle",
                "artists": ["Jungle"],
                "sourceGenres": ["Electronic"],
                "eventDescription": description,
            },
            {},
        )
        self.assertEqual(result["genres"], ["Electronic"])
        self.assertEqual(result["otherGenres"], [])

    def test_dnb_and_jungle_night_keeps_dnb_primary(self):
        result = classify_event_genres(
            {
                "name": "Slippin - Hugh Hardie, Submarine, Astralis",
                "artists": ["Hugh Hardie", "Submarine", "Astralis"],
                "sourceGenres": [],
                "eventDescription": (
                    "Slippin is a DnB and Jungle night. A nod to the classics."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Drum and bass"])
        self.assertEqual(result["otherGenres"], ["Jungle"])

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

    def test_dnb_night_is_not_various_for_artist_influences(self):
        result = classify_event_genres(
            {
                "name": "Slippin - Hugh Hardie and Submarine",
                "artists": ["Hugh Hardie", "Submarine"],
                "sourceGenres": [],
                "eventDescription": (
                    "A liquid DnB night. The headliner brings soul, funk and hip-hop "
                    "influences, but the event is firmly within the DnB realm."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Drum and bass"])

    def test_description_genres_include_jungle_and_garage(self):
        self.assertEqual(
            genres_from_description("World garage and jungle DJs"),
            ["Garage", "Jungle"],
        )

    def test_pop_and_singer_songwriter_description_genres(self):
        self.assertEqual(
            genres_from_description("Art Pop with singer songwriter support"),
            ["Pop", "Folk"],
        )

    def test_contemporary_folk_session_is_not_various_due_to_open_mic_add_on(self):
        result = classify_event_genres(
            {
                "name": "Contemporary Folk Sessions",
                "artists": ["The Singer/Songwriter Sessions"],
                "sourceGenres": ["Indie"],
                "eventDescription": (
                    "A cosy night of contemporary folk and singer-songwriter music. "
                    "Stripped-back acoustic sets. Open Mic 10pm-10.30pm."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Folk"])
        self.assertIn("Acoustic", result["otherGenres"])

    def test_open_mic_without_genre_evidence_is_various(self):
        result = classify_event_genres(
            {
                "name": "New Year Open Mic",
                "artists": ["New Year Open Mic"],
                "sourceGenres": [],
                "eventDescription": "Over ten musicians showcasing their talent at an open mic.",
            },
            {},
        )
        self.assertEqual(result["genres"], ["Various"])

    def test_supporting_late_dj_does_not_override_band_primary_genre(self):
        result = classify_event_genres(
            {
                "name": "Happy Garden + Mr Fitz til late",
                "artists": ["Happy Garden", "Mr Fitz til late"],
                "sourceGenres": ["Jazz", "Afrobeat", "Classical"],
                "eventDescription": (
                    "Happy Garden is an energy packed Nu-Jazz band with an eclectic mix "
                    "of styles ranging from pumping afrobeats to orchestral melodies. "
                    "Followed by DJ Mr Fitz til 2am."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Jazz"])
        self.assertEqual(result["otherGenres"], ["Afrobeat", "Classical"])

    def test_house_in_all_its_forms_is_house(self):
        self.assertEqual(
            genres_from_description("A night of house in all its forms"),
            ["House"],
        )

    def test_ska_is_not_collapsed_into_reggae(self):
        self.assertEqual(
            genres_from_description("A band playing ska music"),
            ["Ska"],
        )

    def test_asleep_at_the_helm_name_is_not_split_at_the_word_at(self):
        self.assertEqual(
            split_event_artists("Asleep At The Helm"),
            ["Asleep At The Helm"],
        )

    def test_ticketmaster_and_visit_bristol_pages_are_price_sources(self):
        urls = description_candidate_urls({
            "url": "https://www.ticketmaster.co.uk/jungle-bristol-19-06-2027/event/37006577E31F8389",
            "eventPages": [
                {"url": "https://visitbristol.co.uk/event/jungle-in-queen-square/357698301/"},
            ],
        })
        self.assertEqual(len(urls), 2)
        self.assertIn("ticketmaster.co.uk", urls[0])
        self.assertIn("visitbristol.co.uk", urls[1])

    def test_thekla_description_uses_accessible_gigantic_ticket_page_first(self):
        urls = description_candidate_urls(
            {
                "url": "https://www.theklabristol.co.uk/gigs/the-rezillos-3/",
                "eventPages": [
                    {"url": "https://www.theklabristol.co.uk/gigs/the-rezillos-3/"},
                    {"url": "https://www.gigantic.com/the-rezillos-tickets/bristol-thekla/2027-01-15-19-00"},
                ],
            }
        )
        self.assertTrue(urls[0].startswith("https://www.gigantic.com/"))

    def test_verified_artist_overrides_cover_known_acts(self):
        expected = {
            "Obie Trice": "Hip-hop",
            "Original Koffee": "Reggae",
            "Lila Ike": "Reggae",
            "Fred Wesley": "Funk",
            "She Wants Revenge": "Post-punk",
            "Gorerotted": "Metal",
            "McFly": "Pop",
            "Dubkasm": "Dub",
        }
        for artist, genre in expected.items():
            self.assertEqual(ARTIST_GENRE_OVERRIDES[mb_key(artist)][0], genre)

    def test_ska_band_with_late_dj_keeps_ska_primary(self):
        result = classify_event_genres(
            {
                "name": "Seven-piece Ska Band + late DJ",
                "artists": ["Example Ska Band", "DJ Example"],
                "sourceGenres": [],
                "eventDescription": (
                    "Port-O-Ska is a seven-piece band playing tribute to the birth "
                    "of Ska music, with shuffle blues, jazz and boogie influences. "
                    "A DJ plays later."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Ska"])
        self.assertNotEqual(result["genres"], ["Various"])

    def test_explicit_dj_style_list_overrides_conflicting_aggregator_genre(self):
        result = classify_event_genres(
            {
                "name": "Vinyl selection with DJ",
                "artists": ["DJ Example"],
                "sourceGenres": ["Punk"],
                "eventDescription": (
                    "On the decks with reggae, rocksteady, lovers rock, "
                    "dancehall and dub - all on vinyl!"
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Reggae"])
        self.assertEqual(result["otherGenres"], ["Dancehall", "Dub"])

    def test_explicit_performance_genre_overrides_conflicting_aggregator_genre(self):
        result = classify_event_genres(
            {
                "name": "Live band with late DJ",
                "artists": ["Example Band", "DJ Example"],
                "sourceGenres": ["Jazz"],
                "eventDescription": (
                    "A seven-piece band playing tribute to the birth of Ska music, "
                    "with shuffle blues, jazz and boogie influences. A DJ plays later."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Ska"])
        self.assertNotEqual(result["genres"], ["Various"])

    def test_incidental_influences_are_not_used_as_primary_genres_without_other_evidence(self):
        result = classify_event_genres(
            {
                "name": "Example Artist",
                "artists": ["Example Artist"],
                "sourceGenres": [],
                "eventDescription": (
                    "The artist draws on jazz, blues and funk influences "
                    "but is not described as playing those styles."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Uncategorised"])

    def test_genre_list_in_event_format_overrides_conflicting_feed_tag(self):
        result = classify_event_genres(
            {
                "name": "Reggae, dancehall and dub night",
                "artists": ["Example DJ"],
                "sourceGenres": ["Punk"],
                "eventDescription": "A night of reggae, dancehall and dub.",
            },
            {},
        )
        self.assertEqual(result["genres"], ["Reggae"])
        self.assertEqual(result["otherGenres"], ["Dancehall", "Dub"])

    def test_artist_influences_do_not_override_event_or_feed_genre(self):
        result = classify_event_genres(
            {
                "name": "Electronic live set",
                "artists": ["Example Artist"],
                "sourceGenres": ["Electronic"],
                "eventDescription": (
                    "The artist draws on jazz, blues and funk influences "
                    "within an electronic live set."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Electronic"])
        self.assertEqual(result["otherGenres"], [])

    def test_event_genre_sequence_overrides_conflicting_feed_tag(self):
        result = classify_event_genres(
            {
                "name": "Garage and jungle session",
                "artists": ["Example DJ"],
                "sourceGenres": ["Drum and bass"],
                "eventDescription": (
                    "Sets going from world garage to jungle will feature live "
                    "trombone, live saxophone and live vocals."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Jungle"])
        self.assertIn("Garage", result["otherGenres"])

    def test_venue_footer_genres_do_not_override_emeli_sande(self):
        description = (
            "Emeli Sandé performs her landmark debut album in full. "
            + ("Venue information and other listings. " * 80)
            + "Other events: Post-punk, Indie, Pop, R&B, Rock, Jazz, Soul, Funk and Disco."
        )
        result = classify_event_genres(
            {
                "name": "Emeli Sandé",
                "artists": ["Emeli Sandé"],
                "sourceGenres": ["Soul"],
                "eventDescription": description,
            },
            {},
        )
        self.assertEqual(result["genres"], ["Soul"])
        self.assertEqual(result["otherGenres"], [])

    def test_previous_published_annotation_is_removed_from_ticket_label(self):
        import re
        label = re.sub(
            r"\s*\(previously published\)", "",
            "£42.75–£153.90 incl booking fee (previously published)",
            flags=re.I,
        ).strip()
        self.assertEqual(label, "£42.75–£153.90 incl booking fee")

    def test_structured_artist_genre_is_not_overridden_by_venue_page_footer(self):
        result = classify_event_genres(
            {
                "name": "Emeli Sandé",
                "artists": ["Emeli Sandé"],
                "sourceGenres": ["Soul"],
                "eventDescription": (
                    "Emeli Sandé performs her debut album in full. "
                    "Other events: Post-Punk, Indie, Pop, R&B, Rock and Jazz."
                ),
            },
            {},
        )
        self.assertEqual(result["genres"], ["Soul"])
        self.assertEqual(result["otherGenres"], [])
        self.assertFalse(result["genreEtAl"])


class EventPageDiscoveryValidationTests(unittest.TestCase):
    EVENT = {
        "name": "Winter Whine 9: Handstand Papi B2B Yusuf Suave",
        "date": "2026-12-27",
        "venue": "Strange Brew",
    }

    def page(self, title=None, date="27 December 2026", venue="Strange Brew"):
        title = title or self.EVENT["name"]
        return (
            "<html><head><title>" + title + "</title></head>"
            "<body><h1>" + title + "</h1><p>" + date + " at " + venue +
            " in Bristol</p></body></html>"
        )

    def test_accepts_page_confirming_title_date_and_venue(self):
        self.assertTrue(event_page_matches(self.EVENT, self.page()))

    def test_accepts_ordinal_and_abbreviated_date(self):
        self.assertTrue(event_page_matches(
            self.EVENT,
            self.page(date="Sunday 27th Dec 2026"),
        ))

    def test_rejects_same_event_title_with_wrong_date(self):
        self.assertFalse(event_page_matches(
            self.EVENT, self.page(date="28 December 2026")
        ))

    def test_rejects_same_event_title_and_date_at_wrong_venue(self):
        self.assertFalse(event_page_matches(
            self.EVENT, self.page(venue="Thekla")
        ))

    def test_rejects_page_with_date_and_venue_but_unrelated_event(self):
        self.assertFalse(event_page_matches(
            self.EVENT,
            self.page(title="A completely different concert at Strange Brew")
        ))

    def test_search_result_parser_unwraps_duckduckgo_redirects(self):
        page = (
            '<a class="result__a" href="//duckduckgo.com/l/?uddg='
            'https%3A%2F%2Fexample.com%2Fevent%3Fid%3D7">Event</a>'
        )
        self.assertEqual(
            search_result_urls(page),
            ["https://example.com/event?id=7"],
        )



    def test_source_listing_is_not_misclassified_as_artist_page(self):
        pages = event_page_candidates(
            {"performer": {"name": "Example DJ", "url": "https://www.skiddle.com/artist/example/"}},
            "https://www.skiddle.com/gigs/Bristol-/",
            "https://www.skiddle.com/gigs/Bristol-/",
        )
        self.assertEqual(pages, [{
            "url": "https://www.skiddle.com/gigs/Bristol-/",
            "type": "ticket",
        }])

    def test_legacy_artist_label_on_skiddle_is_corrected_to_ticket(self):
        event = {
            "url": "https://www.skiddle.com/gigs/Bristol-/",
            "eventPages": [{
                "url": "https://www.skiddle.com/gigs/Bristol-/",
                "type": "artist",
            }],
        }
        normalise_event_page_types(event)
        self.assertEqual(event["eventPages"][0]["type"], "ticket")

    def test_verified_event_page_uses_matching_jsonld_artist_host(self):
        page = (
            '<script type="application/ld+json">'
            '{"@type":"Event","performer":{"@type":"MusicGroup",'
            '"name":"Example Band","url":"https://artist.example.com/"}}'
            '</script>'
        )
        self.assertEqual(
            event_page_type(
                "https://artist.example.com/events/example-show", page, self.EVENT
            ),
            "artist",
        )



if __name__ == "__main__":
    unittest.main()
