import json, shutil, subprocess, pathlib, pytest
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_chartlab_maths():
    out = subprocess.run(["node", str(pathlib.Path(__file__).parent / "chartlab_check.js")], capture_output=True, text=True, check=True).stdout
    bad = [n for n, ok in json.loads(out.strip().splitlines()[-1]) if not ok]
    assert not bad, bad
