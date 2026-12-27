"""Project-local document identity shared by import and ordinary writes."""


def identity_value(value):
    return "" if value is None else str(value).strip().casefold()


def identity_key(name, document_number, company):
    """Within a project and company, prefer the number and fall back to the name."""
    number = identity_value(document_number)
    kind, value = ("number", number) if number else ("name", identity_value(name))
    return kind, value, identity_value(company)
