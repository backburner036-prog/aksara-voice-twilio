import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from fastapi.testclient import TestClient

from aksara.agent import BusinessConfig, Receptionist
from main import create_app


@pytest.fixture()
def receptionist():
    return Receptionist(config=BusinessConfig())


@pytest.fixture()
def client(receptionist):
    return TestClient(create_app(receptionist))
