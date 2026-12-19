import json, shutil, subprocess, pathlib, pytest
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_auto_fibonacci_levels_exact_and_no_lookahead():
    r = subprocess.run(["node", str(pathlib.Path(__file__).parent / "fib_check.js")], capture_output=True, text=True, check=True).stdout.splitlines()
    a, b = json.loads(r[0]), json.loads(r[1])
    assert a["ok"] and a["up"] and a["hi"] == 201 and a["lo"] == 99
    assert abs(a["r618"] - (201 - 0.618 * 102)) < 1e-6 and abs(a["e1272"] - (99 + 1.272 * 102)) < 1e-6
    assert b["i1"] <= 51 - b["K"]
