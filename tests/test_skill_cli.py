import json
import subprocess
import sys
from pathlib import Path


def cli(*args, check=True):
    exe = Path(sys.executable).with_name("venturelab.exe" if sys.platform == "win32" else "venturelab")
    return subprocess.run([exe, *map(str, args)], check=check, capture_output=True, text=True)


def test_local_skill_custom_input_and_log_privacy(tmp_path):
    skill = "venturelab-market-sizing"
    info = json.loads(cli("skills", "show", skill).stdout)
    private = "private-operator-scope"
    source = info["example_input"] | {"fixture": False, "geography": private, "deployment_capacity": 2}
    file = tmp_path / "scenario.json"
    file.write_text(json.dumps(source))
    args = ("skills", "run", skill, "--input", file)
    result = cli("--log-json", *args, "--expected-hash", info["content_hash"])
    executed = json.loads(result.stdout)
    assert executed["output"]["annual_som_run_rate"] == "9600"
    assert executed["output"]["scope"]["geography"] == private
    assert executed["result"]["usage"]["billing_kind"] == "local"
    event = json.loads(result.stderr)
    assert (event["event"], event["outcome"]) == ("skill_run", "success")
    assert private not in result.stderr
    assert cli(*args, "--expected-hash", "0" * 64, check=False).returncode != 0
    file.write_text(json.dumps({**source, "conversion": "25"}))
    rejected = cli("--log-json", *args, check=False)
    assert rejected.returncode != 0
    assert '"outcome":"failed"' in rejected.stderr and private not in rejected.stderr
