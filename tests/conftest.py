import pytest

from rolescout.config import Config


@pytest.fixture
def cfg() -> Config:
    return Config.load("config/config.yaml")
