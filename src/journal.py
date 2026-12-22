"""Errors go to a small file next to the settings, so that a complaint can carry
more than "it does not work". It holds no key presses, and the user's folder is
cut out of the paths."""
import faulthandler
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import platform
import re
import sys
import threading

from PySide6.QtCore import QtMsgType, qInstallMessageHandler

from profiles import PROFILE
from version import VERSION

NAME = "errors.log"
LOG = logging.getLogger("rainy")
HOME = re.compile(re.escape(str(Path.home())).replace(re.escape("\\"), r"[\\/]+"), re.IGNORECASE)


class Plain(logging.Formatter):
    def format(self, record):
        return HOME.sub("~", super().format(record))


class Once(logging.Filter):
    """The same trouble thirty times a second is one line, not a full disk."""

    def __init__(self):
        super().__init__()
        self.seen = set()

    def filter(self, record):
        if record.levelno < logging.ERROR:
            return True
        key = (record.getMessage(), logging.Formatter().formatException(record.exc_info) if record.exc_info else "")
        if key in self.seen or len(self.seen) > 200:
            return False
        self.seen.add(key)
        return True


def start(folder=None):
    folder = Path(folder or PROFILE.parent)
    handler = RotatingFileHandler(folder / NAME, maxBytes=200_000, backupCount=1, encoding="utf-8", delay=True)
    handler.setFormatter(Plain("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    handler.addFilter(Once())
    LOG.handlers[:] = [handler]
    LOG.setLevel(logging.INFO)
    LOG.propagate = False
    LOG.info("Rainy Studio %s, Windows %s, Python %s", VERSION, platform.version(), platform.python_version())
    sys.excepthook = lambda kind, error, trace: LOG.error("Unexpected error", exc_info=(kind, error, trace))
    threading.excepthook = lambda args: LOG.error(
        "Unexpected error in a thread", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    qInstallMessageHandler(
        lambda kind, context, text: None if kind in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg)
        else LOG.error("Qt: %s", text))
    # A crash inside a library leaves no Python error. Its trace waits for the next start.
    crash = folder / "crash.log"
    try:
        if crash.exists() and crash.stat().st_size:
            LOG.error("The last run left a crash trace\n%s", crash.read_text("utf-8", "replace")[-20_000:])
        start.crash = crash.open("w", encoding="utf-8")
        faulthandler.enable(start.crash)
    except OSError as error:
        LOG.error("No crash trace: %s", error)


class Link:
    """Writes down when the keyboard comes and goes, not every failed try."""

    def __init__(self):
        self.state = None

    def note(self, news, about):
        """Lines from the link itself, with what was going on at that moment."""
        while news:
            LOG.info("%s (%s)", news.pop(0), about)

    def lost(self, error, idle=None):
        """idle: seconds without typing, when somebody counts them. After five
        minutes over the air the keyboard goes to sleep, which is no error."""
        if self.state != "lost":
            self.state = "lost"
            LOG.info("No answer from the keyboard%s: %s",
                     "" if idle is None else f" after {idle / 60:.1f} min without typing", error)

    def found(self, port, version):
        if self.state != (port, version):
            self.state = (port, version)
            LOG.info("Keyboard found: %s, extension V%s", port, version)
