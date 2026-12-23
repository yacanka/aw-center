"""Display asset identifiers shared by the web and offline project pickers."""

import re

ARTWORK_KEY = re.compile(r"img-[a-f0-9]{28}")
MAX_ARTWORK_BYTES = 512 * 1024


def is_project_image(data):
    return 12 <= len(data) <= MAX_ARTWORK_BYTES and data.startswith(b"RIFF") and data[8:12] == b"WEBP"
