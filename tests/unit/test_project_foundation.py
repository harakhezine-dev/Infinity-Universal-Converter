from app.main import main


def test_application_entry_point():
    assert main() == 0


def test_project_version():
    from importlib.metadata import version

    assert version("infinity-universal-converter") == "3.0.0"
