"""Validate proposed panel changes against tracking subscriptions in batches."""

from collections import defaultdict

from rest_framework.exceptions import ValidationError

from .import_groups import batches
from .models import TrackingProfile
from .panel_assignments import recipient_assignments
from .services import require_tracking_recipients


def tracking_panel_errors(changes):
    profiles = {}
    selected = defaultdict(set)
    for batch in batches(changes):
        profiles_query = TrackingProfile.objects.filter(document_id__in=batch)
        for document_id, mode, enabled, person_id in profiles_query.values_list(
            "document_id", "responsible_mode", "notification_enabled", "responsible_people",
        ):
            profiles[document_id] = (mode, enabled)
            if person_id is not None:
                selected[document_id].add(person_id)

    panel_ids = {item["panel"] for document_id in profiles for item in changes[document_id]
                 if item["panel"] is not None}
    people = defaultdict(set)
    for batch in batches(panel_ids):
        for panel_id, chapter, person_id in recipient_assignments(batch).order_by().values_list(
            "panel_id", "ata_chapter__ata", "person_id",
        ):
            people[panel_id, chapter].add(person_id)

    errors = {}
    for document_id, (mode, enabled) in profiles.items():
        allowed = set()
        for item in changes[document_id]:
            for chapter in (None, *item["ata_chapters"]):
                allowed.update(people.get((item["panel"], chapter), ()))
        try:
            require_tracking_recipients(mode, enabled, selected[document_id], allowed)
        except ValidationError as error:
            errors[document_id] = error
    return errors
