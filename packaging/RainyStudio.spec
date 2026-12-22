# pyinstaller packaging/RainyStudio.spec
# Makes dist/RainyStudio.exe, one file to carry around, and dist/RainyStudio, a folder
# for the installer: it starts faster, nothing has to be unpacked first.
import sys
from importlib.metadata import distribution
from pathlib import Path

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
from version import VERSION

datas, binaries, hiddenimports = collect_all('soundcard')
datas += [(str(SRC / 'fonts'), 'fonts'),
          (str(SRC / 'firmware' / '*.patch'), 'firmware'),
          (str(ROOT / 'LICENSE'), 'licenses'), (str(ROOT / 'docs' / 'THIRD-PARTY.md'), 'licenses'),
          (str(ROOT / 'packaging' / 'LGPL-3.0.txt'), 'licenses'), (str(ROOT / 'packaging' / 'GPL-3.0.txt'), 'licenses')]
python = Path(sys.base_prefix) / 'LICENSE.txt'
if python.exists():
    datas.append((str(python), 'licenses/python'))
for name in ('hidapi', 'numpy', 'SoundCard', 'cffi', 'materialyoucolor'):
    for file in distribution(name).files:
        if 'licenses' in file.parts and file.suffix != '.py':
            datas.append((str(file.locate()), 'licenses/' + name))

numbers = tuple(int(n) for n in VERSION.split('-')[0].split('.')) + (0,)
info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[StringFileInfo([StringTable('040904B0', [
        StringStruct('FileDescription', 'Rainy Studio'), StringStruct('ProductName', 'Rainy Studio'),
        StringStruct('FileVersion', VERSION), StringStruct('ProductVersion', VERSION),
        StringStruct('OriginalFilename', 'RainyStudio.exe')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])])

a = Analysis([str(SRC / 'studio.py')], pathex=[str(SRC)], binaries=binaries, datas=datas, hiddenimports=hiddenimports)
pyz = PYZ(a.pure)
look = dict(name='RainyStudio', console=False, upx=False, icon=str(SRC / 'logo.ico'), version=info)
single = EXE(pyz, a.scripts, a.binaries, a.datas, [], **look)
folder = COLLECT(EXE(pyz, a.scripts, [], exclude_binaries=True, **look), a.binaries, a.datas,
                 name='RainyStudio', upx=False)
