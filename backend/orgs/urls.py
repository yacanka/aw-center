from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .contact_access import account, mail_settings, permissions
from .views import (
    PanelImportConfirmView,
    PanelImportPreviewView,
    PanelViewSet,
    PersonViewSet,
    ResponsibleAssignmentViewSet,
    UploadPeople,
)


router = DefaultRouter()
router.register("panels", PanelViewSet, basename="project-panels")
router.register(
    "responsible-assignments",
    ResponsibleAssignmentViewSet,
    basename="project-responsible-assignments",
)
router.register("people", PersonViewSet, basename="project-people")

urlpatterns = [
    path("people/<int:pk>/account/", account, name="contact-account"),
    path("permissions/", permissions, name="contact-permissions"),
    path("mail-settings/", mail_settings, name="contact-mail-settings"),
    path(
        "panels/imports/preview/",
        PanelImportPreviewView.as_view(),
        name="project-panel-import-preview",
    ),
    path(
        "panels/imports/confirm/",
        PanelImportConfirmView.as_view(),
        name="project-panel-import-confirm",
    ),
    path("people/import/", UploadPeople.as_view(), name="project-people-import"),
    path("", include(router.urls)),
]
