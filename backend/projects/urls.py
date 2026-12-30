from django.urls import path

from . import management
from .api import project_catalog, project_image, project_overview


urlpatterns = [
    path("management/", management.manage_projects),
    path("management/doors/verify/", management.verify_doors_target),
    path("management/order/", management.reorder),
    path("management/artwork/", management.images),
    path("management/artwork/<slug:key>/", management.preview_image),
    path("items/<slug:slug>/artwork/", project_image),
    path("management/settings/", management.manage_settings),
    path("management/items/<slug:slug>/", management.manage_item),
    path("management/items/<slug:slug>/history/", management.history),
    path("management/items/<slug:slug>/certificate/", management.certificate),
    path("management/items/<slug:slug>/cover-template/", management.cover_template),
    path("imports/preview/", management.preview),
    path("imports/confirm/", management.confirm),
    path("export/", management.export),
    path("", project_catalog, name="project-catalog"),
    path("overview/", project_overview, name="project-overview"),
]
