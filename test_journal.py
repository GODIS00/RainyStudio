"""The error log: what gets in, what stays out."""
import faulthandler
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from PySide6.QtCore import qInstallMessageHandler, qWarning

import journal


class JournalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        hooks = sys.excepthook, threading.excepthook
        self.addCleanup(self.stop, *hooks)

    def stop(self, *hooks):
        sys.excepthook, threading.excepthook = hooks
        qInstallMessageHandler(None)
        faulthandler.disable()
        journal.start.crash.close()
        self.close()

    def close(self):
        for handler in journal.LOG.handlers:
            handler.close()
        journal.LOG.handlers.clear()

    def text(self):
        return (self.folder / journal.NAME).read_text("utf-8")

    def test_errors(self):
        journal.start(self.folder)
        self.assertIn(journal.VERSION, self.text())
        for _ in range(30):
            try:
                raise ValueError(f"no such file {Path.home() / 'secret' / 'a.json'}")
            except ValueError:
                sys.excepthook(*sys.exc_info())
        thread = threading.Thread(target=lambda: 1 / 0)
        thread.start()
        thread.join()
        qWarning("a Qt warning")
        text = self.text()
        self.assertEqual(text.count("ValueError: no such file"), 1)
        self.assertIn("ZeroDivisionError", text)
        self.assertIn("Qt: a Qt warning", text)
        self.assertIn("secret", text)
        self.assertNotIn(str(Path.home()).casefold(), text.casefold())
        self.assertNotIn(str(Path.home()).replace("\\", "\\\\").casefold(), text.casefold())

    def test_crash_trace(self):
        (self.folder / "crash.log").write_text("Fatal: access violation", "utf-8")
        journal.start(self.folder)
        self.assertIn("access violation", self.text())
        self.assertEqual((self.folder / "crash.log").stat().st_size, 0)

    def test_link(self):
        journal.start(self.folder)
        link = journal.Link()
        for _ in range(3):
            link.found("2,4 ГГц", 8)
        for _ in range(3):
            link.lost("silence", 301)
        link.found("2,4 ГГц", 8)
        link.lost("cable out")
        text = self.text()
        self.assertEqual(text.count("Keyboard found: 2,4 ГГц, extension V8"), 2)
        self.assertEqual(text.count("after 5.0 min without typing: silence"), 1)
        self.assertIn("No answer from the keyboard: cable out", text)


if __name__ == "__main__":
    unittest.main()
