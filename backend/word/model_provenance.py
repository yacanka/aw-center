"""Safe model-set identity for private document outputs and installation checks."""

from hashlib import sha256
from pathlib import Path
import re

from django.conf import settings


def model_set_id():
    root = Path(settings.MODEL_RUNTIME_DIR)
    models = [Path(getattr(settings, key)) for key in (
        "WORD_ANALYZER_BI_MODEL", "WORD_ANALYZER_CROSS_MODEL",
        "WORD_TRANSLATION_TR_EN_MODEL", "WORD_TRANSLATION_EN_TR_MODEL",
    )]
    if (root.name == "ai-models" and root.parent.parent.name == "sets"
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", root.parent.name)
            and all(model.is_relative_to(root) for model in models)):
        return root.parent.name

    # Unmanaged installations have no manifest ID. Hash the selected configuration
    # without disclosing any directory or model configuration in the artifact.
    digest = sha256()
    for model in models:
        digest.update(str(model).encode("utf-8") + b"\0")
        config = model / "config.json"
        try:
            with config.open("rb") as stream:
                digest.update(stream.read(1024 * 1024))
        except OSError:
            digest.update(b"unavailable")
    return f"unmanaged-config-{digest.hexdigest()[:20]}"
