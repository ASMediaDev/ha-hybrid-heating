import pytest
pytest_plugins = "pytest_homeassistant_custom_component"
@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield

import pathlib, custom_components as _cc
_cc.__path__.append(str(pathlib.Path(__file__).parents[1] / "custom_components"))
