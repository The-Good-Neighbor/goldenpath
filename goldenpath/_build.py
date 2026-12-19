"""Copy repo templates, modules, and recipes into the wheel. Imported only while building."""
from pathlib import Path
import shutil
from setuptools.command.build_py import build_py

def _copy_tree(source, dest):
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)

class build_py_with_templates(build_py):
    def run(self):
        super().run()
        root = Path(__file__).resolve().parents[1]
        packaged = Path(self.build_lib) / "goldenpath"
        _copy_tree(root / "templates", packaged / "builtin_templates")
        _copy_tree(root / "modules", packaged / "builtin_modules")
        _copy_tree(root / "recipes", packaged / "builtin_recipes")
        example = root / "examples" / "targets.yaml"
        if example.is_file():
            shutil.copyfile(example, packaged / "builtin_targets.yaml")
