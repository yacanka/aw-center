"""Project features, role mapping and display assets for the web and offline catalog."""

import re

# Feature keys are distinct from permission domains. Order is part of catalog serialization.
PROJECT_FEATURES = ("certification", "office", "doors", "jira", "docproof", "teamcenter", "numarator")
ROLE_FEATURE = {"compliance": "certification", "organization": "certification", "jira": "jira"}

ARTWORK_KEY = re.compile(r"img-[a-f0-9]{28}")
MAX_ARTWORK_BYTES = 512 * 1024


def is_project_image(data):
    return 12 <= len(data) <= MAX_ARTWORK_BYTES and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
