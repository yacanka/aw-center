"""Display asset identifiers shared by the web and offline project pickers."""

import re

ARTWORK_KEY = re.compile(r"[a-z0-9_-]{1,32}")
MAX_ARTWORK_BYTES = 512 * 1024


def is_project_image(data):
    return 12 <= len(data) <= MAX_ARTWORK_BYTES and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
