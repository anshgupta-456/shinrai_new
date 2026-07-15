import io
import unittest

from PIL import Image

import adapter


class OvisOcrAdapterTests(unittest.TestCase):
    def test_clean_markdown_removes_nonportable_crop_tags(self) -> None:
        value = 'Title\n\n<img src="images/bbox_1_2_3_4.jpg" />\n\nBody'
        self.assertEqual(adapter.clean_markdown(value), "Title\n\nBody")

    def test_page_markdown_preserves_page_boundaries(self) -> None:
        self.assertEqual(adapter.page_markdown(["one", "two"]), "<PAGE>\none\n<PAGE>\ntwo")

    def test_decoded_image_is_rgb_and_released(self) -> None:
        source = Image.new("L", (32, 32), color=255)
        payload = io.BytesIO()
        source.save(payload, format="PNG")
        with adapter.decoded_pages(payload.getvalue(), "drawing.png") as pages:
            self.assertEqual(len(pages), 1)
            self.assertEqual(pages[0].mode, "RGB")
            self.assertGreaterEqual(pages[0].width * pages[0].height, adapter.MIN_PIXELS)

    def test_unknown_extension_fails_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "unsupported document type"):
            with adapter.decoded_pages(b"not an image", "drawing.exe"):
                pass


if __name__ == "__main__":
    unittest.main()
