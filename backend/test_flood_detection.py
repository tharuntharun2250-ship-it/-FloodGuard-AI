import unittest

from flood_detection import (
    build_study_payload,
    normalize_asf_catalog,
    parse_asf_acquisition,
)


def acquisition(product_id, acquired_at, *, track=92, browse=None):
    return {
        "productName": product_id,
        "startTime": acquired_at,
        "platform": "Sentinel-1A",
        "flightDirection": "DESCENDING",
        "track": track,
        "subswath": "IW1",
        "polarization": ["VV", "VH"],
        "processingDate": acquired_at,
        "pgeVersion": "2.1.0",
        "processingLevel": "RTC",
        "browse": browse or [],
        "stringFootprint": (
            "POLYGON ((80 12.9, 80.5 12.9, 80.5 13.2, "
            "80 13.2, 80 12.9))"
        ),
    }


class FloodDetectionCatalogTests(unittest.TestCase):
    def test_normalizes_asf_single_list_wrapper(self):
        items = [{"productName": "scene"}]
        self.assertEqual(normalize_asf_catalog([items]), items)

    def test_default_pair_requires_matching_orbit_tile_and_polarizations(self):
        prefix = "OPERA_L2_RTC-S1_T092-196463-IW1_"
        scenes = [
            acquisition(
                prefix + "20231130T003230Z_20231130T125046Z_S1A_30_v1.0",
                "2023-11-30T00:32:30Z",
            ),
            acquisition(
                prefix + "20240117T003227Z_20240117T120023Z_S1A_30_v1.0",
                "2024-01-17T00:32:27Z",
            ),
            acquisition(
                "OPERA_L2_RTC-S1_T092-196462-IW1_20240117T003224Z_20240117T120023Z_S1A_30_v1.0",
                "2024-01-17T00:32:24Z",
            ),
        ]

        payload = build_study_payload(scenes)

        self.assertEqual(
            payload["default_pair"]["before_id"],
            scenes[0]["productName"],
        )
        self.assertEqual(
            payload["default_pair"]["after_id"],
            scenes[1]["productName"],
        )
        self.assertEqual(payload["default_pair"]["days_after_event"], 43)
        self.assertEqual(len(payload["acquisitions"]), 2)
        self.assertIsNone(payload["analysis"]["area_hectares"])
        self.assertIsNone(payload["analysis"]["extent"])

    def test_does_not_create_pair_from_different_relative_orbits(self):
        prefix = "OPERA_L2_RTC-S1_T092-196463-IW1_"
        payload = build_study_payload(
            [
                acquisition(
                    prefix + "20231130T003230Z_pre",
                    "2023-11-30T00:32:30Z",
                    track=92,
                ),
                acquisition(
                    prefix + "20240117T003227Z_post",
                    "2024-01-17T00:32:27Z",
                    track=93,
                ),
            ]
        )

        self.assertIsNone(payload["default_pair"])
        self.assertIn("No compatible", payload["comparison_caveat"])

    def test_does_not_select_a_pair_from_a_tile_that_misses_chennai(self):
        prefix = "OPERA_L2_RTC-S1_T092-196463-IW1_"
        scenes = [
            acquisition(
                prefix + "20231130T003230Z_pre",
                "2023-11-30T00:32:30Z",
            ),
            acquisition(
                prefix + "20240117T003227Z_post",
                "2024-01-17T00:32:27Z",
            ),
        ]
        scenes[0]["stringFootprint"] = (
            "POLYGON ((80 12.5, 80.5 12.5, 80.5 12.8, "
            "80 12.8, 80 12.5))"
        )
        scenes[1]["stringFootprint"] = scenes[0]["stringFootprint"]

        payload = build_study_payload(scenes)

        self.assertIsNone(payload["default_pair"])
        self.assertEqual(payload["acquisitions"], [])

    def test_accepts_only_https_asf_opera_browse_previews(self):
        safe_url = (
            "https://datapool.asf.alaska.edu/BROWSE/OPERA-S1/"
            "scene_BROWSE_thumbnail.png"
        )
        scene = acquisition(
            "OPERA_L2_RTC-S1_T092-196463-IW1_20231130T003230Z_pre",
            "2023-11-30T00:32:30Z",
            browse=[
                "http://datapool.asf.alaska.edu/BROWSE/OPERA-S1/unsafe.png",
                "https://example.invalid/BROWSE/OPERA-S1/unsafe.png",
                safe_url,
            ],
        )

        parsed = parse_asf_acquisition(scene)

        self.assertEqual(parsed["browse_url"], safe_url)


if __name__ == "__main__":
    unittest.main()
