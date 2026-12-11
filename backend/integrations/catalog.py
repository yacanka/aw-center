"""Non-secret capability catalog for AW Center integrations."""

import importlib.util
import shutil
from pathlib import Path

from django.conf import settings

from integrations.teamcenter.services import integration_status as teamcenter_status
from integrations.ai.config import configuration_status


def integration_catalog():
    """Return configuration readiness for supported integrations."""

    return [
        _jira_integration(),
        _teamcenter_integration(),
        _doors_integration(),
        _docproof_integration(),
        _numarator_integration(),
        _office_integration(),
        _ai_integration(),
        _ai_chat_integration(),
        _media_integration(),
    ]


def _jira_integration():
    configured = bool(settings.JIRA_URL)
    return _item(
        "jira",
        "JIRA",
        configured,
        "Change control, issue creation, subtasks, attachments and traceability.",
        ["change-control", "issues", "attachments", "workflow"],
        "/jira",
        details=(
            "Use Watcher to follow parent issues and see which subtasks still need attention. "
            "The tools you can use depend on your AW Center project role and Jira permissions."
        ),
    )


def _teamcenter_integration():
    status = teamcenter_status()
    return _item(
        "teamcenter",
        "Teamcenter",
        status["configured"],
        "PLM saved queries, object properties and controlled updates.",
        ["plm", "saved-queries", "objects", "properties"],
        "/teamcenter/agent",
        details=(
            "Run a saved Teamcenter query to find records using familiar search fields. "
            "Open a result to inspect its properties before making a supported update."
        ),
    )


def _doors_integration():
    from integrations.doors.services import integration_status

    status = integration_status()
    return _item(
        "doors",
        "IBM Rational DOORS",
        status["available"],
        "Requirements modules, object discovery and controlled DXL automation.",
        ["requirements", "dxl", "objects", "traceability"],
        "/doors/agent",
        details=(
            "Browse a requirements module to inspect its objects and attributes. "
            "A running Windows DOORS worker is required to execute queued operations."
        ),
        configured=status["configured"],
    )


def _docproof_integration():
    configured = bool(settings.DOCPROOF_URL)
    return _item(
        "docproof",
        "DocProof",
        configured,
        "Published document issue lookup for compliance workflows.",
        ["documents", "published-issue", "compliance"],
        None,
        details=(
            "When preparing a compliance document, use the DocProof result to compare the "
            "published issue with the issue recorded in AW Center."
        ),
    )


def _numarator_integration():
    from integrations.numarator.client import is_configured

    configured = bool(
        settings.NUMARATOR_BASE_URL
        and settings.NUMARATOR_PROJECT_FORMATS
    )
    return _item(
        "numarator",
        "Numarator",
        configured,
        "Controlled number allocation for compliance cover pages.",
        ["document-numbering", "cover-pages", "compliance"],
        None,
        details=(
            "When a compliance cover page needs a document number, AW Center requests one from "
            "Numarator using the format configured for that project."
        ),
        configured=configured and any(
            is_configured(str(project_slug))
            for project_slug in settings.NUMARATOR_PROJECT_FORMATS
        ),
    )


def _office_integration():
    packages = ("openpyxl", "docx", "pypdf", "extract_msg")
    ready = all(importlib.util.find_spec(package) for package in packages)
    return _item(
        "office",
        "Office Document Toolkit",
        ready,
        "Excel, Word, PDF and Outlook parsing, comparison and generation.",
        ["excel", "word", "pdf", "outlook"],
        "/compare/excel",
        details=(
            "Compare workbook revisions to identify changed rows and cells before handing off an "
            "updated file. Presentation previews also need local conversion tools."
        ),
    )


def _media_integration():
    executable = settings.FFMPEG_EXECUTABLE
    ready = bool(shutil.which(executable) or Path(executable).is_file())
    return _item(
        "media",
        "Media Toolkit",
        ready,
        "Bounded FFmpeg conversion and output-size estimation.",
        ["video", "audio", "images", "conversion"],
        "/media-converter",
        details=(
            "Choose an output format and settings, then preview the estimated file size before "
            "queuing a conversion. The final size can vary with the source and encoding settings."
        ),
    )


def _ai_integration():
    models = (
        settings.WORD_TRANSLATION_TR_EN_MODEL,
        settings.WORD_TRANSLATION_EN_TR_MODEL,
        settings.WORD_ANALYZER_BI_MODEL,
        settings.WORD_ANALYZER_CROSS_MODEL,
    )
    runtimes = ("transformers", "sentence_transformers")
    ready = all(importlib.util.find_spec(runtime) for runtime in runtimes) and all(
        Path(model).is_dir() for model in models
    )
    return _item(
        "ai",
        "Local AI Toolkit",
        ready,
        "Private local-model Word translation and explainable compliance analysis.",
        ["translation", "document-analysis", "local-models", "document-privacy"],
        "/accelerator",
        details=(
            "Translate Word documents between Turkish and English or review a document for "
            "compliance. Both workflows run the configured models on the AW Center host."
        ),
    )


def _ai_chat_integration():
    configured = configuration_status() == "configured"
    return _item(
        "ai-chat", "AI Chat Service", configured,
        "Configured remote chat access; availability and response quality are not checked.",
        ["chat", "application-guidance"], None,
        details=(
            "Open Assistant to ask how to navigate AW Center or complete a workflow. "
            "It can point you to tools available to your account."
        ),
    )


def _item(identifier, name, ready, description, capabilities, route, *, details, configured=None):
    return {
        "id": identifier,
        "name": name,
        "category": "external" if identifier not in {"office", "media", "ai"} else "local",
        "status": "ready" if ready else "attention",
        "configured": ready if configured is None else configured,
        "description": description,
        "details": details,
        "capabilities": capabilities,
        "route": route,
        "platform": "windows" if identifier == "doors" else "cross-platform",
    }
