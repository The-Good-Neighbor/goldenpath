"""Copy repo templates into the wheel. Imported only while building."""
from pathlib import Path
import shutil
from setuptools.command.build_py import build_py

class build_py_with_templates(build_py):
    def run(self):
        super().run()
        root = Path(__file__).resolve().parents[1]
        source = root / "templates"
        dest = Path(self.build_lib) / "goldenpath" / "builtin_templates"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(source, dest)
        example = root / "examples" / "targets.yaml"
        if example.is_file():
            shutil.copyfile(example, Path(self.build_lib) / "goldenpath" / "builtin_targets.yaml")
