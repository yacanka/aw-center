"""Derive independent Fernet keys for personal integration credentials."""

import base64

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings


def decode_master_key(value):
    if not isinstance(value, str):
        raise ValueError("Invalid integration master key.")
    key = base64.urlsafe_b64decode(value)
    if len(key) != 32 or base64.urlsafe_b64encode(key).decode("ascii") != value:
        raise ValueError("Invalid integration master key.")
    return key


def credential_cipher(provider):
    master = decode_master_key(settings.INTEGRATION_CREDENTIAL_ENCRYPTION_KEY)
    environment = "local" if settings.AWCENTER_DEPLOYMENT_MODE == "development" else "production"
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=f"awcenter:integration-credential:v1:{environment}:{provider}".encode("ascii"),
    ).derive(master)
    return Fernet(base64.urlsafe_b64encode(key))
