"""Project-local document identity shared by import and ordinary writes."""


def identity_value(value):
    return "" if value is None else str(value).strip().casefold()


def document_identity(name, cover_number, document_number):
    return tuple(identity_value(value) for value in (name, cover_number, document_number))


def compatible_identity(incoming, existing):
    if incoming[0] != existing[0]:
        return False
    incoming_numbers, existing_numbers = incoming[1:], existing[1:]
    if not any(incoming_numbers) or not any(existing_numbers):
        return True
    shared = [(left, right) for left, right in zip(incoming_numbers, existing_numbers) if left and right]
    return bool(shared) and all(left == right for left, right in shared)
