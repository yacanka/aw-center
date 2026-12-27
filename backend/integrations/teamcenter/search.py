"""Active Workspace 2025-06 Finder request and bounded result projection."""

from datetime import datetime
from typing import Any

from .exceptions import TeamcenterProtocolError

MAX_OFFSET = 100_000


def search_body(text: str, start: int, limit: int) -> dict[str, Any]:
    """Keep the installed full-text provider's defaults, varying only text and page."""
    if not 1 <= len(text.strip()) <= 512 or not 0 <= start <= MAX_OFFSET or not 1 <= limit <= 100:
        raise ValueError("Invalid Teamcenter search page.")
    return {
        "columnConfigInput": {
            "clientName": "", "clientScopeURI": "", "columnsToExclude": [],
            "hostingClientName": "", "operationType": "",
        },
        "inflateProperties": True,
        "noServiceData": False,
        "saveColumnConfigData": {
            "clientScopeURI": "", "columnConfigId": "", "columns": [], "scope": "", "scopeName": "",
        },
        "searchInput": {
            "attributesToInflate": [
                "object_name", "checked_out_user", "object_desc", "release_status_list",
                "date_released", "fnd0InProcess", "awp0CellProperties",
            ],
            "columnFilters": [],
            "cursor": {"endIndex": 0, "endReached": False, "startIndex": 0, "startReached": False},
            "focusObjUid": "",
            "internalPropertyName": "",
            "maxToLoad": limit,
            "maxToReturn": limit,
            "pagingType": "",
            "providerName": "Awp0FullTextSearchProvider",
            "searchCriteria": {
                "dcpSortByDataProvider": "true", "forceThreshold": "true",
                "getGroupedCategories": "true", "limitedFilterCategoriesEnabled": "true",
                "listOfExpandedCategories": "", "savedSearchUid": "",
                "searchFromLocation": "global", "searchString": text.strip(),
            },
            "searchFilterFieldSortType": "Priority",
            "searchFilterMap6": {},
            "searchSortCriteria": [],
            "startIndex": start,
        },
    }


def service_data(payload):
    data = payload.get("ServiceData", payload.get("serviceData", payload))
    if not isinstance(data, dict):
        raise TeamcenterProtocolError("Invalid Teamcenter service data.")
    return data


def model_objects(data):
    models = data.get("modelObjects", {})
    if not isinstance(models, dict):
        raise TeamcenterProtocolError("Invalid Teamcenter model collection.")
    return models


def property_values(model, name, *, display=False):
    """Return None when the property is unavailable, preserving known empty lists."""
    props = model.get("props") if isinstance(model, dict) else None
    prop = props.get(name) if isinstance(props, dict) else None
    if not isinstance(prop, dict):
        return None
    values = prop.get("uiValues") if display else prop.get("dbValues")
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        return None
    return values


def release_timestamp(values):
    """Keep the vendor offset, normalizing compact offsets for browser ISO parsing."""
    if not values:
        return None
    try:
        timestamp = datetime.fromisoformat(values[0].strip())
    except ValueError:
        return None
    return timestamp.isoformat() if timestamp.tzinfo is not None else None


def cell_fields(model):
    """Parse label\\:value, splitting only once so descriptions can contain delimiters."""
    fields = {}
    for cell in property_values(model, "awp0CellProperties") or []:
        name, separator, value = cell.partition(":")
        name = name.removesuffix("\\")
        if separator and name.strip():
            fields[name.strip()] = value.strip()
    return fields


def summary(uid, model):
    if not isinstance(model, dict) or model.get("uid", uid) != uid:
        raise TeamcenterProtocolError("Missing Teamcenter result object.")
    fields = cell_fields(model)
    statuses = property_values(model, "release_status_list", display=True)
    dates = property_values(model, "date_released")
    return {
        "uid": uid,
        "type": model.get("type") if isinstance(model.get("type"), str) else "",
        "name": next(iter(property_values(model, "object_name") or []), fields.get("Name", "")),
        "revision": next(iter(property_values(model, "item_revision_id") or []), fields.get("Revision", "")),
        "description": next(iter(property_values(model, "object_desc") or []), ""),
        "statuses": statuses or property_values(model, "release_status_list") or [],
        **({"released_at": release_timestamp(dates)} if dates is not None else {}),
        "cells": fields,
    }


def search_page(payload, start, limit):
    """Return only direct hits, in server order, excluding inflated related models."""
    data = service_data(payload)
    models = model_objects(data)
    total = payload.get("totalFound")
    if type(total) is not int or total < 0:
        total = None
    hits = data.get("plain", [] if total == 0 else None)
    if not isinstance(hits, list) or len(hits) > limit:
        raise TeamcenterProtocolError("Invalid Teamcenter result page.")
    if not all(isinstance(uid, str) and uid for uid in hits):
        raise TeamcenterProtocolError("Invalid Teamcenter result reference.")
    end = start + len(hits)
    more = end < total if total is not None else len(hits) == limit
    return {
        "results": [summary(uid, models.get(uid)) for uid in hits],
        "start": start,
        "total": total,
        "next_start": end if hits and more and end <= MAX_OFFSET else None,
    }
