"""Build the standalone Windows client with the locked release environment."""
from argparse import ArgumentParser
from importlib.metadata import files
from pathlib import Path
import os
import shutil
import sys
import tkinter

from PyInstaller.__main__ import run
from PyInstaller.archive.readers import CArchiveReader
from prism.d3d import compile_shader


def main():
    if tkinter.TkVersion<9 or sys.maxsize<=2**32:
        raise SystemExit("需要 Windows x64 Python 和 Tk 9。")
    os.chdir(Path(__file__).resolve().parent)
    parser=ArgumentParser()
    parser.add_argument("--distpath",type=Path,default=Path("dist/windows"))
    output=parser.parse_args().distpath
    build=Path("build/windows")
    licenses=build/"licenses"
    licenses.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(Path(sys.base_prefix)/"LICENSE.txt",licenses/"CPython.txt")
    shutil.copyfile("THIRD_PARTY.txt",licenses/"THIRD_PARTY.txt")
    for package,suffix in [("Pillow","licenses/LICENSE"),("psutil","/LICENSE"),
                           ("pywin32","licenses/win32/License.txt"),("PyInstaller","licenses/COPYING.txt")]:
        source=next(p for p in files(package) if ".dist-info/" in str(p) and str(p).endswith(suffix))
        shutil.copyfile(source.locate(),licenses/(package+".txt"))
    name="Co-exdoC-Windows-x64"
    assets=["assets/FloorMirror.ico","assets/codex.ico","assets/Nocturne.png","assets/Orbit.png","assets/Gate.png",
            "assets/Inlay.png","assets/Keycap.png","assets/Current.webp","assets/Pigment.webp","assets/Contour.png",
            "codex.recipe.json","quit-instance.ps1",
            "prism/paint.hlsl","prism/circuit.hlsl"]
    args=["--onefile","--windowed","--noupx","--icon",str(Path(assets[0]).resolve()),"--name",name,
          "--distpath",str(output),"--specpath",str(build),"--workpath",str(build/"work")]
    for item in [*map(Path,assets),*licenses.glob("*.txt")]:
        dest="licenses" if item.parent==licenses else item.parent.as_posix()
        args.extend(["--add-data",f"{item.resolve()}:{dest}"])
    for stage in ("vs","ps"):
        shader=build/f"paint.{stage}.cso"
        shader.write_bytes(compile_shader(stage.encode()))
        args.extend(["--add-data",f"{shader.resolve()}:prism"])
        assets.append(f"prism/{shader.name}")
    run([*args,str(Path("launcher.pyw").resolve())])
    exe=output/(name+".exe")
    bundled={p.replace(chr(92),"/") for p in CArchiveReader(str(exe)).toc}
    missing=set(assets+["licenses/"+p.name for p in licenses.glob("*.txt")])-bundled
    if missing:
        raise SystemExit(f"缺少资源 {sorted(missing)}")
    print(exe.resolve())


if __name__=="__main__":
    main()
