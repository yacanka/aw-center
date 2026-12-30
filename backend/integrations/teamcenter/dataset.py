"""Read one authorized named reference without forwarding the SOA session to FMS."""

import re
from dataclasses import dataclass, field
from urllib.parse import quote

import requests
from django.conf import settings
from django.utils.text import get_valid_filename

from awcenter.outbound_urls import normalize_outbound_base_url
from integrations.tls import NoTargetAuth, configure_session_tls

from .exceptions import (
    TeamcenterConfigurationError, TeamcenterConnectionError, TeamcenterHTTPError, TeamcenterProtocolError,
)
from .models import ModelReference
from .response import declared_content_length, read_bounded_content
from .search import model_objects, property_values, service_data


@dataclass(frozen=True, slots=True)
class DatasetFile:
    filename: str
    content: bytes = field(repr=False)


def files_root():
    """Use the deployment's FMS files collection only. Missing configuration disables downloads."""
    try:
        return normalize_outbound_base_url(settings.TEAMCENTER_FMS_FILES_URL, require_https=True)
    except ValueError:
        raise TeamcenterConfigurationError("An HTTPS FMS files URL is required.") from None


def _read_ticket(payload, uid):
    """SOA maps can be serialized as parallel key/value arrays or a UID dictionary."""
    tickets = payload.get("tickets")
    if isinstance(tickets, dict) and len(tickets) == 1:
        ticket = tickets.get(uid)
    elif (isinstance(tickets, list) and len(tickets) == 2
          and all(isinstance(part, list) and len(part) == 1 for part in tickets)):
        key = tickets[0][0]
        reference = key.get("uid") if isinstance(key, dict) else key
        ticket = tickets[1][0] if reference == uid else None
    else:
        ticket = None
    if (not isinstance(ticket, str) or not re.fullmatch(r"[!-~]{1,8192}", ticket)
            or "\\" in ticket or any(part in {".", ".."} for part in ticket.split("/"))):
        raise TeamcenterProtocolError("Invalid Teamcenter file ticket.")
    return ticket


def _reject_redirect(response, **_kwargs):
    # Requests may buffer the redirect body while constructing Response.next.
    if response.is_redirect:
        response.close()
        raise TeamcenterHTTPError(response.status_code)


def _download(config, root, ticket):
    # The ticket is an opaque path segment, never a URL, browser parameter or session cookie.
    try:
        with requests.Session() as session:
            session.auth = NoTargetAuth()
            configure_session_tls(session, config.verify_ssl)
            response = session.get(
                f"{root}/{quote(ticket, safe='')}", timeout=config.timeout, verify=config.verify_ssl,
                stream=True, allow_redirects=False, headers={"Accept-Encoding": "identity"},
                hooks={"response": _reject_redirect},
            )
            if response.status_code != 200:
                response.close()
                # A rejected file ticket does not invalidate the user's SOA session.
                raise TeamcenterHTTPError(response.status_code)
            media_type = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
            if (media_type in {"text/html", "application/xhtml+xml", "application/problem+json"}
                    or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
                response.close()
                raise TeamcenterProtocolError("FMS returned an unexpected content type.")
            length = declared_content_length(response)
            content = read_bounded_content(response, config.max_response_bytes)
            if not content or ("Content-Length" in response.headers and len(content) != length):
                raise TeamcenterProtocolError("Incomplete FMS file.")
            return content
    except (requests.RequestException, TeamcenterConnectionError):
        raise TeamcenterConnectionError("FMS download failed.") from None


def download_dataset(client, dataset, file_uid):
    root = files_root()
    if client.config.verify_ssl is False:
        raise TeamcenterConfigurationError("FMS requires TLS verification.")
    data = service_data(client.get_properties([dataset], ["ref_list"]))
    refs = property_values(model_objects(data).get(dataset.uid), "ref_list")
    if refs is None:
        raise TeamcenterProtocolError("Dataset references unavailable.")
    if file_uid is None and len(refs) == 1:
        file_uid = refs[0]
    if not file_uid or len(file_uid) > 128 or file_uid not in refs:
        raise ValueError("Select a file belonging to this dataset.")
    file = ModelReference(file_uid, "ImanFile")
    file_data = service_data(client.get_properties([file], ["original_file_name"]))
    model = model_objects(file_data).get(file_uid)
    names = property_values(model, "original_file_name")
    if not names or len(names) != 1 or model.get("type") != "ImanFile":
        raise TeamcenterProtocolError("Dataset file metadata unavailable.")
    name = names[0].strip()
    if not re.fullmatch(r'[^/\\:\x00-\x1f\x7f]{1,200}', name) or not re.search(r"[\w-]", name):
        raise TeamcenterProtocolError("Invalid dataset filename.")
    filename = get_valid_filename(name)
    payload = client.call(client.config.endpoints.file_read_tickets, {"files": [file.to_json()]}, idempotent=True)
    return DatasetFile(filename, _download(client.config, root, _read_ticket(payload, file_uid)))
