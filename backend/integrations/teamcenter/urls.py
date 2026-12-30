from django.urls import path

from . import views
from .job_views import create_property_update_job, review_property_update

urlpatterns = [
    path("property-update-jobs/<uuid:job_id>/proposal/", review_property_update, name="teamcenter_update_proposal"),
    path("status/", views.status_view, name="teamcenter_status"),
    path("probe/", views.probe, name="teamcenter_probe"),
    path("document-issue/", views.document_issue, name="teamcenter_document_issue"),
    path("search/", views.search, name="teamcenter_search"),
    path("items/resolve/", views.get_item, name="teamcenter_get_item"),
    path("objects/where-used/", views.where_used, name="teamcenter_where_used"),
    path("objects/related/", views.related, name="teamcenter_related"),
    path("objects/workflow-status/", views.workflow_status, name="teamcenter_workflow_status"),
    path("datasets/download/", views.download_dataset, name="teamcenter_download_dataset"),
    path("objects/compare/", views.compare, name="teamcenter_compare"),
    path("saved-queries/", views.saved_queries, name="teamcenter_saved_queries"),
    path("saved-queries/execute/", views.execute_saved_query, name="teamcenter_execute_query"),
    path("objects/load/", views.load_objects, name="teamcenter_load_objects"),
    path("objects/properties/", views.get_properties, name="teamcenter_get_properties"),
    path(
        "property-update-jobs/",
        create_property_update_job,
        name="teamcenter_property_update_job",
    ),
]
