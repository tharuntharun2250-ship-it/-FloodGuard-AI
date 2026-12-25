import importlib.util
import unittest

from flood_detection import FloodDetectionError


if importlib.util.find_spec("numpy") is None:
    raise unittest.SkipTest("Optional SAR dependencies are not installed.")

import numpy as np

from flood_processing import (
    _catalog_asset,
    classify_land_to_water_change,
    otsu_threshold,
)


class FloodRasterProcessingTests(unittest.TestCase):
    def test_pooled_otsu_threshold_separates_two_backscatter_populations(self):
        threshold = otsu_threshold([-26, -25, -24, -23, -8, -7, -6, -5])

        self.assertGreater(threshold, -24)
        self.assertLess(threshold, -8)

    def test_change_mask_excludes_stable_and_missing_pixels(self):
        candidate = classify_land_to_water_change(
            np.array([-10.0, -25.0, -10.0, -10.0]),
            np.array([-25.0, -10.0, -25.0, -25.0]),
            np.array([True, True, False, False]),
            -20.0,
        )

        self.assertEqual(candidate.tolist(), [True, False, False, False])

    def test_catalog_asset_must_be_https_asf_vh_geo_tiff_for_selected_product(self):
        product_id = "OPERA_L2_RTC-S1_T092-196460-IW1_20231130_v1.0"
        item = {
            "productName": product_id,
            "downloadUrl": (
                "https://datapool.asf.alaska.edu/OPERA-S1/"
                f"{product_id}_VH.tif"
            ),
        }

        url, filename = _catalog_asset([item], product_id)

        self.assertTrue(url.startswith("https://datapool.asf.alaska.edu/"))
        self.assertTrue(filename.endswith("_VH.tif"))

    def test_catalog_asset_rejects_non_asf_download_hosts(self):
        product_id = "OPERA_L2_RTC-S1_T092-196460-IW1_20231130_v1.0"
        item = {
            "productName": product_id,
            "downloadUrl": f"https://example.invalid/{product_id}_VH.tif",
        }

        with self.assertRaises(FloodDetectionError):
            _catalog_asset([item], product_id)


if __name__ == "__main__":
    unittest.main()
