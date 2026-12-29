"""Install the per-user macOS acoustic timer from an initialized checkout."""

import os
import plistlib
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
label = "org.elementlab.continuous"
log = root / ".element/continuous"
if not (root / ".element/lab.sqlite").is_file() or not (root / ".venv/bin/python").is_file():
    raise SystemExit("Initialize the local Element lab and virtual environment first.")
log.mkdir(mode=0o700, exist_ok=True)
path = Path.home() / "Library/LaunchAgents" / (label + ".plist")
domain = f"gui/{os.getuid()}"
config = {
    "Label": label,
    "WorkingDirectory": str(root),
    "RunAtLoad": True,
    "StartInterval": 600,
    "Nice": 12,
    "ProgramArguments": [str(root / ".venv/bin/python"), "-u", "-m", "element.continuous"],
    "EnvironmentVariables": {
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "ELEMENT_HOME": str(log.parent),
    },
    "StandardOutPath": str(log / "worker.log"),
    "StandardErrorPath": str(log / "errors.log"),
}
path.parent.mkdir(parents=True, exist_ok=True)
if path.exists() and plistlib.loads(path.read_bytes()) != config:
    raise SystemExit(f"Existing configuration differs at {path}")
path.write_bytes(plistlib.dumps(config))
if subprocess.run(
    ["launchctl", "print", domain + "/" + label], check=False, capture_output=True
).returncode:
    subprocess.run(["launchctl", "bootstrap", domain, str(path)], check=True)
