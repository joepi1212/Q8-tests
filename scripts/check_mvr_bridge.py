"""Verify the exact bundled executable speaks the offline JSON stdio protocol."""
import json
import subprocess
import tempfile
from pathlib import Path

exe = Path(__file__).resolve().parents[1] / "mvr-engine.exe"

def main():
    with tempfile.TemporaryDirectory(prefix="q8-mvr-bridge-ci-") as directory:
        for screen in (4096, 4097):
            proc = subprocess.run(
                [str(exe), directory],
                input=json.dumps({"action": "state", "screen": screen}),
                encoding="utf-8", capture_output=True, timeout=15,
            )
            if proc.returncode:
                raise RuntimeError(f"Offline bridge failed for MVR {screen}: {proc.returncode}")
            result = json.loads(proc.stdout)
            if "error" in result or not isinstance(result.get("state", {}).get("sim"), list):
                raise RuntimeError("Engine did not return the expected offline state")
            if not result["state"]["sim"]:
                raise RuntimeError("Engine returned an empty offline fixture")
    print("MVR bridge stdio smoke passed for both screens")

if __name__ == "__main__":
    main()
