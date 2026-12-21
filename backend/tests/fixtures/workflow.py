"""Explicit catalog fixture and synthetic DDF policy for test workers."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import override_settings


class CatalogTestMixin:
    """Opt in to the synthetic catalog only in TestCase classes that depend on it."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        seed_projects()


def sample_catalog():
    return json.loads(Path(__file__).with_name("project_catalog.json").read_text(encoding="utf-8"))


def seed_projects():
    from orgs.models import (Project, ProjectCapability, ProjectGroup, ProjectComponent,
                             ProjectConfiguration, CatalogSettings)
    if Project.objects.filter(slug="hys").exists():
        return
    groups = {}
    links, configs, components = [], [], []
    for row in sample_catalog()["projects"]:
        group = row.pop("group")
        if group and group["key"] not in groups:
            groups[group["key"]] = ProjectGroup.objects.create(**group)
        domains = row.pop("capabilities")
        controller = row.pop("dcc_controller")
        project = Project.objects.create(group=groups[group["key"]] if group else None, **row)
        links.extend(ProjectCapability(project=project, domain=domain) for domain in domains)
        if "jira" in domains:
            slug = project.slug
            components.append(ProjectComponent(project=project, name=slug.upper(), normalized=slug, position=0))
            configs.append(ProjectConfiguration(
                project=project, dcc_controller=controller, dcc_label=f"Example {slug}",
                dcc_template_name=f"{slug}_dcc_template.docx", mail_template_name=f"{slug}_mail_template",
            ))
    ProjectCapability.objects.bulk_create(links)
    ProjectConfiguration.objects.bulk_create(configs)
    ProjectComponent.objects.bulk_create(components)
    CatalogSettings.objects.create(pk=1, match_text="EXAMPLE", match_label="Example Work Package",
                                   default_label="Example Project", version=1)


@contextmanager
def private_workflow_configuration():
    with TemporaryDirectory() as directory:
        path = Path(directory) / "ddf.json"
        path.write_text(json.dumps({
            "schema_version": 1, "prompt_prefix": "Synthetic classification instructions.\nComments:\n        ",
        }), encoding="utf-8")
        path.chmod(0o600)
        settings = {"DDF_ASSESSMENT_POLICY_FILE": str(path)}
        with override_settings(**settings), patch.dict(os.environ, settings):
            yield settings
