import os
import sys
import tempfile
from pathlib import Path

# Isolated data dir for every test session: never touches the real data/ folder.
os.environ["SARA_DATA"] = tempfile.mkdtemp(prefix="sara-test-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from sara import profile as prof  # noqa: E402


@pytest.fixture
def fake_profile():
    p = prof.load()
    p["personal"].update(first_name="Test", last_name="User", email="test.user@example.com", phone="9876543210", nationality="Indian")
    p["address"].update(city="Bengaluru", state="Karnataka", country="India")
    p["links"]["linkedin"] = "https://linkedin.com/in/test-user"
    p["work"].update(total_experience_years="0", expected_ctc="600000")
    p["authorization"].update(authorized_countries="India", needs_sponsorship="Yes")
    p["cover_letter"] = "Dear {company} team, I'd love to join as {title}."
    return p
