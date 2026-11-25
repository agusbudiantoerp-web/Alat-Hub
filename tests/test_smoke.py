import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
import json
import sqlite3
from io import BytesIO
from PIL import Image
from werkzeug.security import generate_password_hash
from app import app as flask_app, db, init_db, validate_database_path

@pytest.fixture()