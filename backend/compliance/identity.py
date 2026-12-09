"""Project-local document identity shared by import and ordinary writes."""


def identity_value(value):
    return "" if value is None else str(value).strip().casefold()


def identity_key(name, document_number):
    """Numbered documents use their number. Unnumbered documents use their name."""
    number = identity_value(document_number)
    return ("number", number) if number else ("name", identity_value(name))
