import json
from itertools import combinations
from io import BytesIO

from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from compliance.models import DocumentStatus
from orgs.models import Project, ProjectRoleAssignment
from projects.catalog import save_project
from projects.configuration import numarator_project_formats
from tests.fixtures.workflow import sample_catalog


class ProjectManagementTests(TestCase):
    def test_every_feature_combination_round_trips_including_empty(self):
        keys = ("certification", "office", "doors", "jira", "docproof", "teamcenter", "numarator")
        root = "/api/projects/management/"
        for size in range(len(keys) + 1):
            for selection in combinations(keys, size):
                slug = "case-" + "".join("1" if key in selection else "0" for key in keys)
                with self.subTest(slug=slug):
                    response = self.client.post(root, {
                        "name": slug, "slug": slug, "capabilities": list(reversed(selection)),
                    }, format="json")
                    self.assertEqual(response.status_code, 201, response.data)
                    saved = self.client.get(f"{root}items/{slug}/").data
                    self.assertEqual(saved["capabilities"], list(selection))
        download = self.client.get("/api/projects/export/")
        self.assertIn('filename="aw-center-projects.v2.json"', download["Content-Disposition"])
        exported = download.json()
        self.assertEqual(exported["schema_version"], 2)
        self.assertEqual(len(exported["projects"]), 128)
        self.assertEqual(self.upload(exported).status_code, 200)

    def setUp(self):
        self.user = get_user_model().objects.create_superuser("catalog-owner")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_reorder_requires_complete_versions_and_records_changes_atomically(self):
        url = "/api/projects/management/"
        for slug in ("one", "two"):
            self.client.post(url, {"slug": slug, "name": slug, "capabilities": ["certification"]}, format="json")
        rows = [{"slug": "two", "version": 1}, {"slug": "one", "version": 1}]
        url += "order/"
        for invalid in (rows[:1], [rows[0], rows[0]], [rows[1], dict(rows[0], version=2)]):
            self.assertEqual(self.client.post(url, invalid, format="json").status_code, 409)
        Project.objects.filter(slug="two").update(order=9)
        self.assertEqual(self.client.post(url, [rows[0], dict(rows[1], version=2)], format="json").status_code, 409)
        two = Project.objects.get(slug="two")
        self.assertEqual((two.order, two.version, two.changes.count()), (9, 1, 1))
        self.assertEqual(self.client.post(url, rows, format="json").status_code, 204)
        one = Project.objects.get(slug="one")
        self.assertEqual((one.order, one.version, one.changes.get(version=2).fields), (1, 2, ["order"]))
        self.assertEqual(self.client.post(url, rows, format="json").status_code, 409)

    def test_private_artwork_catalog_and_scope(self):
        url = "/api/projects/management/artwork/"
        with TemporaryDirectory() as directory, override_settings(PRIVATE_MEDIA_ROOT=Path(directory)):
            self.assertEqual(self.client.get(url).data, [])
            buffer = BytesIO()
            Image.new("RGB", (30, 20)).save(buffer, "PNG")
            def upload(data):
                return self.client.post(url, {"file": SimpleUploadedFile("Örnek uçak.png", data, "image/png")})
            self.assertEqual(upload(buffer.getvalue()[:16]).status_code, 400)
            result = upload(buffer.getvalue())
            self.assertEqual(result.status_code, 201, result.data)
            self.assertEqual(self.client.get(url).data, [result.data])
            self.assertEqual(result.data["label"], "Örnek uçak")
            self.assertEqual(upload(buffer.getvalue()).status_code, 400)
            key = result.data["key"]
            preview = url + key + "/"
            image = self.client.get(preview)
            self.assertEqual(image["Content-Type"], "image/webp")
            self.assertEqual(Image.open(BytesIO(image.content)).format, "WEBP")
            payload = {"slug":"first", "name":"First", "capabilities":["certification"], "artwork":key}
            self.assertEqual(self.client.post("/api/projects/management/", payload, format="json").status_code, 201)
            self.client.force_authenticate(get_user_model().objects.create_user("observer"))
            self.assertEqual(self.client.get(preview).status_code, 403)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(upload(buffer.getvalue()).status_code, 403)
            path = "/api/projects/items/first/artwork/"
            self.assertEqual(self.client.get(path).status_code, 404)
            ProjectRoleAssignment.objects.create(project=Project.objects.get(slug="first"),
                user=get_user_model().objects.get(username="observer"), domain="compliance", role="viewer")
            self.assertEqual(self.client.get(path).content, image.content)

    def test_retired_artwork_is_not_offered_and_does_not_block_edits(self):
        root = "/api/projects/management/"
        payload = {"slug": "sample", "name": "Sample", "capabilities": ["certification"]}
        self.assertEqual(self.client.post(root, {**payload, "artwork": "kaan"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(root, payload, format="json").status_code, 201)
        project = Project.objects.get(slug="sample")
        project.artwork = "kaan"
        project.save(update_fields=["artwork"])
        endpoint = root + "items/sample/"
        self.assertEqual(self.client.get(endpoint).data["artwork"], "")
        self.assertNotIn("artwork", self.client.get("/api/projects/").data[0]["selection"])
        response = self.client.patch(endpoint, {"version": project.version, "name": "Updated"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["artwork"], "")
        self.assertIn("artwork", project.changes.get(version=project.version + 1).fields)

    def test_empty_install_and_create(self):
        self.assertFalse(Project.objects.exists())
        response = self.client.post("/api/projects/management/", {
            "slug": "sample", "name": "Sample", "capabilities": ["certification"],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.get("/api/projects/").data[0]["slug"], "sample")

    def upload(self, data, token=None, selected=()):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        fields = {"file": SimpleUploadedFile("import.json", raw, "application/json")}
        if token:
            fields.update(confirmation_token=token, selected=json.dumps(selected))
        endpoint = "confirm" if token else "preview"
        return self.client.post(f"/api/projects/imports/{endpoint}/", fields)

    def test_full_import_roundtrip_and_no_spurious_roles(self):
        call_command("check_project_registry")
        data = sample_catalog()
        response = self.upload(data)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([p["status"] for p in response.data["rows"]], ["new"] * 27)
        self.assertFalse(Project.objects.exists())
        selected = [row["slug"] for row in data["projects"]]
        token = response.data["confirmation_token"]
        result = self.upload(data, token, selected)
        self.assertEqual(result.data, {"created": 27, "updated": 0, "skipped": 0, "errors": 0})
        self.assertEqual(Project.objects.filter(enabled=True).count(), 18)
        self.assertEqual(DocumentStatus.objects.filter(value="unknown").count(), 27)
        self.assertFalse(ProjectRoleAssignment.objects.exists())
        self.assertEqual(self.upload(data, token, selected).status_code, 409)
        call_command("check_project_registry")
        self.assertEqual(len(self.client.get("/api/projects/management/").data), 27)
        exported = self.client.get("/api/projects/export/").json()
        for doc in (data, exported):
            self.assertEqual([r["status"] for r in self.upload(doc).data["rows"]], ["same"] * 27)

    def test_partial_changes_and_stale_preview(self):
        first, second = sample_catalog()["projects"][:2]
        doc = {"schema_version": 2, "projects": [first, second]}
        codes = [first["slug"], second["slug"]]
        token = self.upload(doc).data["confirmation_token"]
        self.assertEqual(self.upload(doc, token, codes).status_code, 200)
        for item in doc["projects"]:
            item["name"] = "New"
        token = self.upload(doc).data["confirmation_token"]
        self.assertEqual(self.upload(doc, token, codes[:1]).data["updated"], 1)
        self.assertNotEqual(Project.objects.get(slug=codes[1]).name, "New")
        self.assertEqual(self.upload(doc, token, codes[1:]).status_code, 409)

    def test_unsafe_and_duplicate_input(self):
        for raw in (b'{"schema_version":1,"schema_version":1}', b'[]', b'bad'):
            self.assertEqual(self.upload(raw).status_code, 400)
        item = sample_catalog()["projects"][0]
        data = {"schema_version": 2, "projects": [item, item, dict(item, slug="new", password="bad")]}
        response = self.upload(data).data
        self.assertEqual([r["status"] for r in response["rows"]], ["error"] * 3)
        self.assertNotIn("bad", str(response))
        self.assertEqual(self.upload(data, response["confirmation_token"], ["new"]).status_code, 400)
        self.assertFalse(Project.objects.exists())

    def test_role_manager_cannot_write_or_export(self):
        user = get_user_model().objects.create_user("manager", is_staff=True)
        user.user_permissions.add(Permission.objects.get(codename="manage_project_roles"))
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get("/api/projects/export/").status_code, 403)
        self.assertEqual(self.client.post("/api/projects/management/", {}).status_code, 403)
        self.assertEqual(self.upload(sample_catalog()).status_code, 403)
        guarded = APIClient(enforce_csrf_checks=True)
        guarded.force_login(self.user)
        self.assertEqual(guarded.post("/api/projects/management/", {}).status_code, 403)

    def test_doors_default_is_private_validated_and_versioned(self):
        root = "/api/projects/management/"
        payload = {"name": "Example", "slug": "example", "capabilities": ["certification", "doors"],
                   "doors_module_path": "/Engineering/Register"}
        created = self.client.post(root, payload, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertNotIn("doors_module_path", self.client.get("/api/projects/").data[0])
        base = "/api/projects/example/compliance-documents/"
        for endpoint in ("imports/doors/settings/", "exports/doors/availability/"):
            self.assertEqual(self.client.get(base + endpoint).data["default_module_path"], payload["doors_module_path"])
        item = root + "items/example/"
        for path in ("/Engineering", "/../Register", "relative/path", "/Project//Module", "/Project/Module "):
            self.assertEqual(self.client.patch(item, {"version": 1, "doors_module_path": path}, format="json").status_code, 400)
        self.assertEqual(self.client.get(item).data["doors_module_path"], payload["doors_module_path"])
        self.assertEqual(self.client.patch(item, {"version": 1, "doors_module_path": ""}, format="json").status_code, 200)
        self.assertEqual(self.client.get(item + "history/").data[0]["fields"], ["doors_module_path"])
        self.assertEqual(self.client.get(base + "imports/doors/settings/").data, {"module_path": ""})

    def test_disabling_features_preserves_private_configuration_without_using_it(self):
        url = "/api/projects/management/"
        payload = {
            "name": "Example", "slug": "example", "capabilities": ["certification", "doors", "numarator"],
            "numarator_formats": ["CP"], "doors_module_path": "/Example/Module",
        }
        self.assertEqual(self.client.post(url, payload, format="json").status_code, 201)
        item = url + "items/example/"
        selections = (["certification", "doors"], [], ["numarator"], payload["capabilities"])
        for version, features in enumerate(selections, start=1):
            response = self.client.patch(item, {"version": version, "capabilities": features}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            stored = self.client.get(item).data
            self.assertEqual(stored["doors_module_path"], payload["doors_module_path"])
            self.assertEqual(stored["numarator_formats"], ["CP"])
            self.assertEqual(numarator_project_formats(), {"example": ["CP"]} if "numarator" in features else {})

    def test_versioned_settings_and_catalog(self):
        url = "/api/projects/management/"
        self.client.post(url, {"name": "Example", "slug": "example", "capabilities": ["certification", "numarator"],
                               "numarator_formats": ["CP"]}, format="json")
        item = url + "items/example/"
        for status in (200, 409):
            result = self.client.patch(item, {"version": 1, "label": "Short"}, format="json")
            self.assertEqual(result.status_code, status)
        self.assertEqual(len(self.client.get(item + "history/").data), 2)
        self.assertEqual(numarator_project_formats(), {"example": ["CP"]})
        self.assertNotIn("numarator_formats", self.client.get("/api/projects/").data[0])
        payload = self.client.get(url + "settings/").data
        self.assertEqual(set(payload), {"version", "cover_pages"})
        removed = {**payload, "dashboard_shares": [r"\\server\approved"]}
        self.assertEqual(self.client.patch(url + "settings/", removed, format="json").status_code, 400)
        payload["cover_pages"] = {"match_text": "CP", "match_label": "TC", "default_label": "Other"}
        for status in (200, 409):
            self.assertEqual(self.client.patch(url + "settings/", payload, format="json").status_code, status)
        self.assertEqual(self.client.get(url + "settings/").data, {**payload, "version": payload["version"] + 1})

    def test_issue_check_providers_are_validated_versioned_and_exported(self):
        root = "/api/projects/management/"
        created = self.client.post(root, {
            "name": "Example", "slug": "example", "capabilities": ["certification"],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertNotIn("issue_check_providers", created.data)
        item = root + "items/example/"
        self.assertEqual(self.client.patch(item, {
            "version": 1, "issue_check_providers": ["docproof"],
        }, format="json").status_code, 400)
        for invalid in (["both"], ["docproof", "docproof"], "teamcenter", ["organization"], ["compliance"]):
            response = self.client.patch(item, {
                "version": 1, "capabilities": invalid,
            }, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        response = self.client.patch(item, {
            "version": 1, "capabilities": ["certification", "teamcenter", "docproof"],
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["capabilities"], ["certification", "docproof", "teamcenter"])
        self.assertEqual(self.client.get(item + "history/").data[0]["fields"], ["capabilities"])
        catalog = self.client.get("/api/projects/").data
        self.assertEqual(catalog[0]["issue_check_providers"], ["docproof", "teamcenter"])
        exported = self.client.get("/api/projects/export/").json()
        self.assertEqual(exported["projects"][0]["capabilities"], ["certification", "docproof", "teamcenter"])
        row = {"slug": "example", "capabilities": ["certification", "teamcenter"]}
        upload = {"schema_version": 2, "projects": [row]}
        token = self.upload(upload).data["confirmation_token"]
        self.assertEqual(self.upload(upload, token, ["example"]).status_code, 200)
        self.assertEqual(self.client.get(item).data["capabilities"], ["certification", "teamcenter"])

    def test_expired_wrong_actor_and_changed_upload_require_new_preview(self):
        data = sample_catalog()
        codes = [data["projects"][0]["slug"]]
        token = self.upload(data).data["confirmation_token"]
        other = get_user_model().objects.create_superuser("other-owner")
        self.client.force_authenticate(other)
        self.assertEqual(self.upload(data, token, codes).status_code, 409)
        self.client.force_authenticate(self.user)
        with patch("django.core.signing.time.time", return_value=10**10):
            self.assertEqual(self.upload(data, token, codes).status_code, 409)
        data["projects"][0]["name"] = "Changed"
        self.assertEqual(self.upload(data, token, codes).status_code, 409)
        self.assertFalse(Project.objects.exists())

    def test_late_conflict_rolls_back_every_selected_project_and_history(self):
        data = sample_catalog()
        token = self.upload(data).data["confirmation_token"]
        codes = sorted(row["slug"] for row in data["projects"])[:2]

        def conflict_on_second(values, *args, **kwargs):
            if values["slug"] == codes[1]:
                self.assertTrue(Project.objects.filter(slug=codes[0]).exists())
                raise IntegrityError()
            return save_project(values, *args, **kwargs)

        with patch("projects.transfers.save_project", side_effect=conflict_on_second):
            self.assertEqual(self.upload(data, token, codes).status_code, 409)
        self.assertFalse(Project.objects.exists())
        self.assertFalse(DocumentStatus.objects.exists())
        self.assertFalse(self.user.projectchange_set.exists())

    def test_shared_group_import_and_invalid_rows_leave_other_projects_unchanged(self):
        first = {"slug": "one", "name": "One", "group": {"key": "test", "label": "Shared"},
                 "capabilities": ["jira"], "jira_component": "İlk"}
        other = dict(first, slug="two", jira_component="Two")
        data = {"schema_version": 2, "projects": [first, other]}
        token = self.upload(data).data["confirmation_token"]
        self.assertEqual(self.upload(data, token, ["one", "two"]).status_code, 200)
        data["projects"] = [
            dict(first, group={"key": "test", "label": "Rename"}),
            dict(other, aliases=["ilk"]),
            dict(other, slug="three", jira_component="Three"),
            dict(other, slug=chr(0xd800)),
        ]
        preview = self.upload(data).data
        self.assertEqual([r["status"] for r in preview["rows"]], ["error", "error", "new", "error"])
        response = self.upload(data, preview["confirmation_token"], ["three"])
        self.assertEqual(response.data["created"], 1)
        self.assertEqual(Project.objects.filter(group__label="Shared", version=1).count(), 3)
        change = self.client.patch("/api/projects/management/items/one/", {
            "group": {"key": "test", "label": "Renamed"}, "version": 1,
        }, format="json")
        self.assertEqual(change.status_code, 200)
        self.assertEqual(Project.objects.filter(group__label="Renamed", version=2).count(), 3)

    def test_oversize_upload_and_wrong_schema_are_rejected(self):
        for raw in (b" " * (2 * 1024 * 1024 + 1), {"schema_version": 1, "projects": [{}]}):
            self.assertEqual(self.upload(raw).status_code, 400)
        self.assertFalse(Project.objects.exists())

    def test_failed_certificate_replacement_preserves_verified_file_and_revision(self):
        root = "/api/projects/management/"
        self.client.post(root, {
            "slug": "docs", "name": "Documents", "capabilities": ["certification"],
        }, format="json")
        endpoint = root + "items/docs/certificate/"
        pdf = b"%PDF-1.4\n%%EOF\n"

        def upload(data, version):
            return self.client.post(endpoint, {
                "file": SimpleUploadedFile("certificate.pdf", data, "application/pdf"),
                "version": version,
            })

        with TemporaryDirectory() as folder, override_settings(PRIVATE_MEDIA_ROOT=folder):
            self.assertEqual(upload(pdf, 1).status_code, 200)
            self.assertEqual(upload(pdf, 1).status_code, 409)
            self.assertEqual(upload(b"invalid PDF", 2).status_code, 400)
            with patch("projects.management.MAX_CERTIFICATE_BYTES", len(pdf) - 1):
                self.assertEqual(upload(pdf, 2).status_code, 400)
            project = Project.objects.get(slug="docs")
            self.assertEqual(project.version, 2)
            self.assertEqual(project.changes.count(), 2)
            path = Path(folder) / project.certificate.storage_key
            self.assertEqual(list(Path(folder).rglob("*.pdf")), [path])
            self.assertEqual(path.read_bytes(), pdf)
