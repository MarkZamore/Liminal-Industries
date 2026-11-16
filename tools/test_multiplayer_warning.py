from hashlib import sha256
from io import BytesIO
import unittest
from zipfile import ZipFile

from multiplayer_warning import PATH, apply_default, verify_default, verify_release


class MultiplayerWarningTests(unittest.TestCase):
    def test_present_value_preserves_surrounding_bytes(self):
        source = b"lang:ru_ru\r\nskipMultiplayerWarning:false\r\nresourcePacks:[\"vanilla\"]\r\n"
        expected = source.replace(b"Warning:false", b"Warning:true")
        self.assertEqual(apply_default(source), expected)
        self.assertEqual(apply_default(expected), expected)
        verify_default(expected)

    def test_missing_value_and_missing_file(self):
        self.assertEqual(apply_default(b"lang:ru_ru"), b"lang:ru_ru\nskipMultiplayerWarning:true\n")
        self.assertEqual(apply_default(b""), b"skipMultiplayerWarning:true\n")

    def test_bom_does_not_hide_the_first_option(self):
        bom = b"\xef\xbb\xbf"
        self.assertEqual(apply_default(bom), b"skipMultiplayerWarning:true\n")
        self.assertEqual(apply_default(bom + b"skipMultiplayerWarning:false\nlang:de_de"),
                         b"skipMultiplayerWarning:true\nlang:de_de")

    def test_duplicate_values_do_not_override_the_policy(self):
        source = b"skipMultiplayerWarning:false\nlang:de_de\n skipMultiplayerWarning :false\nfov:0.2\n"
        self.assertEqual(apply_default(source), b"skipMultiplayerWarning:true\nlang:de_de\nfov:0.2\n")

    def test_manifest_guard_checks_real_zip_member_and_pins(self):
        def pin(data):
            return {"sizeBytes": len(data), "sha256": sha256(data).hexdigest()}

        for values, allowed in [(b"skipMultiplayerWarning:true\n", True),
                                (b"skipMultiplayerWarning:false\n", False),
                                (b"lang:de_de\n", False)]:
            with self.subTest(values=values):
                buffer = BytesIO()
                with ZipFile(buffer, "w") as archive:
                    archive.writestr(PATH, values)
                raw = buffer.getvalue()
                file = {"path": PATH, **pin(values)}
                asset = {"name": "kubejs.zip", "kind": "zipRoot", "covers": [PATH], **pin(raw)}
                manifest = {"files": [file], "assets": [asset]}
                if allowed:
                    verify_release(manifest, lambda _: raw)
                    with self.assertRaises(ValueError):
                        verify_release(manifest, lambda _: raw + b"x")
                else:
                    with self.assertRaises(ValueError):
                        verify_release(manifest, lambda _: raw)
        with self.assertRaises(ValueError):
            verify_release({"files": [], "assets": []}, self.fail)
