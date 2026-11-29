"""Verify a locked developer install and an independently installed wheel.

From the repository root run: python scripts/verify_core.py --python 3.12
The selected interpreter and uv must be available. The script uses temporary
environments and databases, and never enables an external provider.
"""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default="3.12", help="Interpreter version for both clean installations")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="venturelab-verify-") as folder:
        temp = Path(folder)
        env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(temp / "dev-env"))
        env.pop("PYTHONPATH", None)
        env.pop("VIRTUAL_ENV", None)

        def run(*argv, cwd=ROOT, capture=False):
            return subprocess.run(
                argv, cwd=cwd, env=env, check=True, text=True, stdout=subprocess.PIPE if capture else None
            ).stdout

        run("uv", "sync", "--locked", "--extra", "graph", "--python", args.python)
        for command in (
            ("ruff", "check", "src", "tests", "scripts"),
            ("ruff", "format", "--check", "src", "tests", "scripts"),
            ("pytest", "-q"),
        ):
            run("uv", "run", "--frozen", "--extra", "graph", "--python", args.python, *command)

        dist = temp / "dist"
        run("uv", "build", "--out-dir", str(dist))
        (wheel,) = dist.glob("*.whl")
        constraints = temp / "constraints.txt"
        run(
            "uv",
            "export",
            "--frozen",
            "--extra",
            "graph",
            "--no-dev",
            "--no-emit-project",
            "--no-hashes",
            "--output-file",
            str(constraints),
            capture=True,
        )
        installed = temp / "wheel-env"
        run("uv", "venv", "--python", args.python, str(installed))
        bin_dir = installed / ("Scripts" if os.name == "nt" else "bin")
        executable = bin_dir / ("venturelab.exe" if os.name == "nt" else "venturelab")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")

        def install(requirement):
            run(
                "uv",
                "pip",
                "install",
                "--python",
                str(python),
                "--constraint",
                str(constraints),
                requirement,
                cwd=temp,
            )

        def cli(*argv):
            return json.loads(run(str(executable), *argv, cwd=temp, capture=True))

        install(str(wheel))
        assert cli("doctor")["langgraph_version"] is None
        assert cli("demo")["status"] == "succeeded"
        benchmarks = cli("benchmarks")
        assert benchmarks["summary"]["products"] == 15
        assert benchmarks["summary"]["trials_failed"] == 0
        pins = cli("skills", "list")
        assert len(pins) == 12
        for pin in pins:
            example = cli(
                "skills", "run", pin["skill_id"], "--example", "--expected-hash", pin["content_hash"]
            )
            assert example["output"]["fixture"] and example["pin"] == pin

        install(f"venturelab[graph] @ {wheel.as_uri()}")
        first = cli("graph-demo")
        assert first["status"] == "succeeded"
        assert cli("graph-demo")["sequence"] == first["sequence"]
        assert cli("history", "--run-id", first["run_id"], "--stage", "publish")["output"]["decision_packet"]
        print(
            f"Verified both installations, 12 packaged procedures and the persisted graph on Python {args.python}."
        )


if __name__ == "__main__":
    main()
