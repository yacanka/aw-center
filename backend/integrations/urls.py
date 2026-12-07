from django.urls import include, path

from .api import integration_catalog_view
from .assistant.views import AssistantCatalogView, AssistantChatView
from .connections.views import PersonalConnectionView


urlpatterns = [
    path("", integration_catalog_view, name="integration-catalog"),
    path("assistant/catalog/", AssistantCatalogView.as_view(), name="assistant-catalog"),
    path("assistant/chat/", AssistantChatView.as_view(), name="assistant-chat"),
    path("<str:provider>/connection/", PersonalConnectionView.as_view(), name="personal-integration-connection"),
    path("jira/", include("integrations.jira.urls")),
]
