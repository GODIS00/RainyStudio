"""The stages of packaging/release.py. Nothing is compiled and the real key is not touched."""
import hashlib
import importlib.util
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import updater

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError as error:
    raise unittest.SkipTest(str(error))

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_script", ROOT / "packaging" / "release.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


class Release(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.dist = Path(place.name)
        key = Ed25519PrivateKey.generate()
        pem = self.dist / "key.pem"
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        for change in (patch.object(script, "DIST", self.dist), patch.object(updater, "KEY", public),
                       patch.dict(os.environ, RAINY_KEY=str(pem)), patch("builtins.print")):
            change.start()
            self.addCleanup(change.stop)

    def files(self):
        return [self.dist / (script.NAME + end) for end in ("-setup.exe", "-portable.zip")]

    def test_seal_covers_the_files_as_they_are(self):
        # They come back from GitHub with a Windows signature, so the hashes are taken last.
        for path in self.files():
            path.write_bytes(b"signed " + path.name.encode())
        script.main(["seal"])
        sums, signature = ((self.dist / name).read_bytes() for name in (updater.SUMS, updater.SIGNATURE))
        for path in self.files():
            self.assertEqual(updater.expected(sums, signature, path.name),
                             hashlib.sha256(path.read_bytes()).hexdigest())

    def test_seal_needs_both_files(self):
        self.files()[0].write_bytes(b"alone")
        with self.assertRaises(SystemExit):
            script.main(["seal"])
        self.assertFalse((self.dist / updater.SUMS).exists())

    def test_pack_takes_the_program_from_dist_and_needs_no_key(self):
        os.environ["RAINY_KEY"] = str(self.dist / "missing.pem")
        (self.dist / "RainyStudio.exe").write_bytes(b"signed program")
        with patch.object(script, "compiler", return_value="iscc"), patch.object(script.subprocess, "run") as run:
            script.main(["pack"])
        self.assertEqual([call.args[0][0] for call in run.call_args_list], ["iscc"])  # nothing is built again
        with zipfile.ZipFile(self.files()[1]) as archive:
            self.assertEqual(archive.read(script.NAME + "/RainyStudio.exe"), b"signed program")

    def test_all_stages_in_order_without_arguments(self):
        done = []
        with patch.multiple(script, build=lambda: done.append("build"), pack=lambda: done.append("pack"),
                            seal=lambda: done.append("seal"), compiler=lambda: "iscc"):
            script.main([])
        self.assertEqual(done, ["build", "pack", "seal"])

    def test_unknown_stage(self):
        with self.assertRaises(SystemExit):
            script.main(["sign"])


if __name__ == "__main__":
    unittest.main()
