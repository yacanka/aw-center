"""High-level bounded Teamcenter adapter."""

import re
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from .auth import CookieAuthenticator
from .config import TeamcenterClientConfig
from .dataset import DatasetFile, download_dataset
from .exceptions import TeamcenterError, TeamcenterProtocolError
from .models import ModelReference, PropertyUpdate
from .search import model_objects, property_values, search_body, search_page, service_data
from .transport import TeamcenterTransport


class TeamcenterClient:
    """Expose supported Teamcenter query and data-management operations."""

    def __init__(self, config: TeamcenterClientConfig, transport=None) -> None:
        self.config = config
        self.transport = transport or TeamcenterTransport(config)
        self.authenticator = CookieAuthenticator(config, self.transport)
        self.authenticated = False

    def login(self) -> dict[str, Any]:
        """Authenticate the client session."""
        result = self.authenticator.login()
        self.authenticated = True
        return result

    def logout(self) -> None:
        """Terminate the current client session."""
        try:
            if self.authenticated:
                self.authenticator.logout()
        finally:
            self.authenticated = False

    def call(self, service: str, body: dict[str, Any], *, idempotent: bool) -> dict[str, Any]:
        """Call one supported Teamcenter service."""
        if not self.authenticated:
            self.login()
        return self.transport.call(service, body, idempotent=idempotent)

    def server_version(self) -> str:
        """Validate the active session and expose only the server-reported build."""
        info = self.call(self.config.endpoints.session_info, {}, idempotent=True)
        version = info.get("serverVersion")
        if not isinstance(version, str) or not re.fullmatch(r"[Vv]?\d[\w. +()-]{0,95}", version):
            raise TeamcenterProtocolError("Teamcenter did not return a valid server version.")
        return version

    def search(self, text: str, start: int = 0, limit: int = 25) -> dict[str, Any]:
        """Return a page of direct Active Workspace search hits and the next offset."""
        body = search_body(text, start, limit)
        result = self.call(self.config.endpoints.search, body, idempotent=True)
        return search_page(result, start, limit)

    def iter_search(self, text: str, *, maximum: int = 100, page_size: int = 25) -> Iterator[dict]:
        """Yield unique hits in one session. Stop if a provider ignores the offset."""
        if not 1 <= maximum <= 1000 or not 1 <= page_size <= 100:
            raise ValueError("Invalid Teamcenter search limits.")
        seen = set()
        start = 0
        while len(seen) < maximum:
            page = self.search(text, start, min(page_size, maximum - len(seen)))
            previous_count = len(seen)
            for hit in page["results"]:
                if hit["uid"] not in seen:
                    seen.add(hit["uid"])
                    yield hit
            if page["next_start"] is None:
                return
            if len(seen) == previous_count:
                raise TeamcenterProtocolError("Teamcenter search made no progress.")
            start = page["next_start"]

    def find_saved_queries(self) -> dict[str, Any]:
        """Return saved queries visible to the connected user."""
        return self.call(self.config.endpoints.find_saved_queries, {}, idempotent=True)

    def execute_saved_query(self, query_uid, entries, values, maximum) -> dict[str, Any]:
        """Execute a Teamcenter saved query with validated parallel criteria."""
        if not 1 <= len(entries) == len(values) <= 25 or not 1 <= maximum <= 1000:
            raise ValueError("Invalid saved query criteria or limit.")
        query_input = {
            "query": {"uid": query_uid, "type": "ImanQuery"},
            "entries": entries,
            "values": values,
            "maxNumToReturn": maximum,
            "limitList": [],
            "resultsType": 0,
        }
        return self.call(
            self.config.endpoints.execute_saved_queries,
            {"queryInput": [query_input]},
            idempotent=True,
        )

    def get_item(self, item_id: str, revision: str = "", count: int = 1) -> dict[str, Any]:
        """Resolve a part number to one explicit revision or the latest N revisions."""
        if not item_id.strip() or not 1 <= count <= 50:
            raise ValueError("Invalid item lookup.")
        body = {
            "infos": [{"itemId": item_id, "revIds": [revision] if revision else []}],
            "nRev": 1 if revision else count,
        }
        return self.call(self.config.endpoints.get_item, body, idempotent=True)

    def where_used(self, objects, levels=1, precise=False, rule=None) -> dict[str, Any]:
        """Find parent assemblies for a bounded set of revisions."""
        if not 1 <= levels <= 5 or not 1 <= len(objects) <= 25:
            raise ValueError("Invalid where-used request.")
        body = {
            "objects": [item.to_json() for item in objects],
            "numLevels": levels,
            "whereUsedPrecise": precise,
            "rule": rule.to_json() if rule else {"uid": "AAAAAAAAAAAAAA", "type": "unknownType"},
        }
        return self.call(self.config.endpoints.where_used, body, idempotent=True)

    def load_objects(self, uids: Iterable[str]) -> dict[str, Any]:
        """Load Teamcenter objects by UID."""
        identifiers = list(uids)
        if not 1 <= len(identifiers) <= 250:
            raise ValueError("Invalid object batch size.")
        return self.call(self.config.endpoints.load_objects, {"uids": identifiers}, idempotent=True)

    def get_properties(self, objects, properties) -> dict[str, Any]:
        """Read selected properties for Teamcenter model objects."""
        body = {"objects": [item.to_json() for item in objects], "attributes": list(properties)}
        if not 1 <= len(body["objects"]) <= 250 or not 1 <= len(body["attributes"]) <= 100:
            raise ValueError("Invalid property batch size.")
        return self.call(self.config.endpoints.get_properties, body, idempotent=True)

    def get_workflow_status(self, reference: ModelReference) -> dict:
        """Keep process stages and release statuses distinct. Missing fields are not empty stages."""
        names = {"stages": "process_stage_list", "release_statuses": "release_status_list"}
        data = service_data(self.get_properties([reference], names.values()))
        model = model_objects(data).get(reference.uid)
        result = {}
        for key, name in names.items():
            uids = property_values(model, name)
            labels = property_values(model, name, display=True)
            if uids is None or any(not uid.strip() for uid in uids) or (labels and len(labels) != len(uids)):
                raise TeamcenterProtocolError("Workflow status unavailable.")
            result[key] = [
                {"uid": uid, "label": labels[index] if labels else uid} for index, uid in enumerate(uids)
            ]
        return result

    def download_dataset(self, dataset: ModelReference, file_uid: str | None = None) -> DatasetFile:
        """Download one named reference, requiring explicit selection for multi-file datasets."""
        return download_dataset(self, dataset, file_uid)

    def set_properties(
        self, updates: Mapping[ModelReference, Iterable[PropertyUpdate]]
    ) -> dict[str, Any]:
        """Write selected Teamcenter properties without automatic retries."""
        if not 1 <= len(updates) <= 50:
            raise ValueError("Invalid property update batch size.")
        info = [self.property_update_payload(model, values) for model, values in updates.items()]
        result = self.call(self.config.endpoints.set_properties, {"info": info}, idempotent=False)
        data = result.get("ServiceData", result.get("serviceData", result))
        if not isinstance(data, dict) or not isinstance(data.get("updated"), list):
            raise TeamcenterProtocolError("Missing Teamcenter update receipt.")
        updated = {uid for uid in data["updated"] if isinstance(uid, str)}
        if not all(model.uid in updated for model in updates):
            raise TeamcenterProtocolError("Incomplete Teamcenter update receipt.")
        return result

    @staticmethod
    def property_update_payload(model, values) -> dict[str, Any]:
        """Build one Teamcenter property-update payload."""
        return {
            "object": model.to_json(),
            "vecNameVal": [item.to_json() for item in values],
            "timestamp": "",
        }

    def close(self) -> None:
        """Close all network resources."""
        self.transport.close()
        self.authenticated = False

    def __enter__(self) -> "TeamcenterClient":
        try:
            self.login()
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        try:
            try:
                self.logout()
            except TeamcenterError:
                self.authenticated = False
        finally:
            self.close()
