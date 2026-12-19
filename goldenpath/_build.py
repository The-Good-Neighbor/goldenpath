"""Copy repo templates into the wheel. Imported only while building."""
from pathlib import Path
import shutil
from setuptools.command.build_py import build_py

class build_py_with_templates(build_py):
    def run(self):
        super().run()
        source = Path(__file__).resolve().parents[1] / "templates"
        dest = Path(self.build_lib) / "goldenpath" / "builtin_templates"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source, dest)
