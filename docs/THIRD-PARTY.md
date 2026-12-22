# Third-party components

`RainyStudio.exe` contains these components. Their license texts are inside it, in the `licenses` folder.

| Component | License |
|---|---|
| [Python](https://www.python.org/) | PSF License |
| [Qt for Python (PySide6, Shiboken6) and Qt 6](https://doc.qt.io/qtforpython/) | LGPL-3.0 |
| [cython-hidapi](https://github.com/trezor/cython-hidapi) | BSD-3-Clause (one of its options) |
| [NumPy](https://numpy.org/) | BSD-3-Clause and others |
| [SoundCard](https://github.com/bastibe/SoundCard) | BSD-3-Clause |
| [cffi](https://cffi.readthedocs.io/) | MIT-0 |
| [materialyoucolor](https://pypi.org/project/materialyoucolor/) | MIT |
| [Nunito](https://github.com/googlefonts/nunito) | SIL OFL 1.1, see `fonts/OFL.txt`. The arrows, dots and the tick are ours, added by `packaging/glyphs.py` |
| [PyInstaller](https://pyinstaller.org/) bootloader | GPL-2.0 with an exception for bundled programs |

Qt is used under the LGPL. To run the program with another build of Qt, install it into the Python environment and start `python src/studio.py` or build the EXE again, as the README describes. Qt sources: <https://download.qt.io/official_releases/>.

The factory firmware belongs to Wobkey and is not included.
