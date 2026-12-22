import importlib.util
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("update_env", ROOT / "scripts" / "update_env.py")
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)

EXAMPLE = "# about a\nA_KEY=\nB_ON=true   # why\nC_NEW=5\nD_NEW=x\n"


def setup(tmp_path, env: bytes):
    (tmp_path / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    (tmp_path / ".env").write_bytes(env)
    return tmp_path


def test_new_settings_are_added_switched_off_and_yours_stay(tmp_path):
    before = b"A_KEY=my-secret\r\nB_ON=false\r\n#C_NEW=9"
    root = setup(tmp_path, before)
    assert U.update(root) == ["D_NEW"]
    after = (root / ".env").read_bytes()
    assert after.startswith(before + b"\r\n") and b"\r\n# D_NEW=x\r\n" in after
    assert [p.read_bytes() for p in (root / "data").iterdir()] == [before]


def test_a_second_run_changes_nothing(tmp_path):
    root = setup(tmp_path, b"A_KEY=k\n")
    U.update(root)
    once = (root / ".env").read_bytes()
    assert U.update(root) == [] and (root / ".env").read_bytes() == once


def test_the_real_example_file_is_understood():
    names = U.missing("", (ROOT / ".env.example").read_text(encoding="utf-8"))
    assert {"DATA_CARD", "USE_OWN_BROWSER", "ECHO_GUARD"} <= {n.split("=")[0] for n in names}


def test_a_retired_model_is_pointed_out():
    assert U.retired("GEMINI_MODEL=gemini-2.5-flash  # x\n") and not U.retired("GEMINI_MODEL=gemini-3.5-flash-lite\n")


def test_the_version_is_the_same_everywhere():
    import zoha
    in_toml = re.search(r'(?m)^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)
    assert zoha.__version__ == in_toml and f"## [{in_toml}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
