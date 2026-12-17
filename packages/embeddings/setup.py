"""Build a self-contained model wheel. Installed wheels never fetch resources."""

import hashlib
import json
import shutil
from pathlib import Path
from urllib.request import urlopen

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).parent
SPEC = json.loads((ROOT / "encoder.json").read_text(encoding="utf-8"))


class BundleEncoder(build_py):
    def run(self) -> None:
        super().run()
        package = Path(self.build_lib) / "ratifypoint_embeddings"
        shutil.copyfile(ROOT / "encoder.json", package / "encoder.json")
        for name, digest in SPEC["files"].items():
            target = package / Path(name).name
            local = ROOT / "assets" / name
            if local.is_file():
                shutil.copyfile(local, target)
            else:
                url = f"https://huggingface.co/{SPEC['model']}/resolve/{SPEC['revision']}/{name}"
                with urlopen(url, timeout=120) as response, target.open("wb") as dest:
                    shutil.copyfileobj(response, dest)
            with target.open("rb") as artifact:
                actual = hashlib.file_digest(artifact, "sha256").hexdigest()
            if actual != digest:
                raise ValueError(f"{name} expected SHA256 {digest}, received {actual}")


setup(cmdclass={"build_py": BundleEncoder})
