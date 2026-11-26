# PyInstaller spec – zostaví priečinok dist/Tepelko s Tepelko.exe
from PyInstaller.utils.hooks import collect_all
import os

root = os.path.abspath(os.path.join(SPECPATH, ".."))
datas = [(os.path.join(root, "tepelko", "gui", "web"), os.path.join("tepelko", "gui", "web"))]
binaries, hidden = [], []
for pkg in ("CoolProp",):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h

a = Analysis([os.path.join(root, "tepelko_app.py")], pathex=[root], binaries=binaries, datas=datas,
             hiddenimports=hidden + ["openpyxl"],
             excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Tepelko", console=False,
          icon=os.path.join(root, "packaging", "tepelko.ico") if os.path.exists(os.path.join(root, "packaging", "tepelko.ico")) else None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Tepelko")
