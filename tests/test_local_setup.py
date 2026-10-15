from pathlib import Path
import runpy
from dotenv import dotenv_values


def test_partial_local_configuration_is_completed_without_overwriting(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    for name in [
        "APP_DB_PASSWORD",
        "DATABASE_URL",
        "JWT_SECRET",
        "APP_ENV",
        "AUTH_ENABLED",
    ]:
        monkeypatch.delenv(name, raising=False)
    Path(".env").write_text(
        "APP_ENV=local\nAUTH_ENABLED=false\n# preserve my configuration\n"
    )
    runpy.run_module("scripts.init_local", run_name="__main__")
    first = Path(".env").read_text()
    values = dotenv_values(".env")
    assert values["AUTH_ENABLED"] == "false" and values["APP_ENV"] == "local"
    assert "# preserve my configuration" in first
    assert len(values["APP_DB_PASSWORD"]) >= 32
    assert values["APP_DB_PASSWORD"] in values["DATABASE_URL"]
    runpy.run_module("scripts.init_local", run_name="__main__")
    assert Path(".env").read_text() == first
