# PyInstaller spec for the one-file binary. Build with:  pyinstaller main.spec
#
# A plain `pyinstaller --onefile main.py` builds a binary that crashes:
# - numpy 2.x loads submodules that PyInstaller 6.12.0 does not find on its own
# - transformers opens its own module files by path at run time, so it is shipped as
#   plain .py files ("py"); torch reads its source for some features ("pyz+py")
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

hiddenimports = collect_submodules("numpy")
datas = []
for package in ("transformers", "torch", "tokenizers", "huggingface_hub", "safetensors",
                "accelerate", "tqdm", "regex", "packaging", "filelock", "numpy", "pyyaml"):
    datas += copy_metadata(package)

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    module_collection_mode={"transformers": "py", "torch": "pyz+py"},
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="main",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)
