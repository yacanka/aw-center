"""Verified account details that share the lifetime of a personal connection."""

from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class DocProofUser:
    login_name: str
    name: str
    member_email: str

    def __post_init__(self):
        for value in (self.login_name, self.name, self.member_email):
            if not isinstance(value, str) or len(value) > 255 or (value and not value.isprintable()):
                raise ValueError("Invalid DocProof member field.")
        if not self.login_name.strip() or not self.name.strip():
            raise ValueError("Missing DocProof member identity.")
