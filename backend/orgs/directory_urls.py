from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .contact_access import directory
from .views import SharedPeopleViewSet, UploadPeople


router = SimpleRouter()
router.register("people", SharedPeopleViewSet, basename="shared-people")

urlpatterns = [
    path("directory/", directory, name="contact-directory"),
    path("people/import/", UploadPeople.as_view(), name="shared-people-import"),
    path("", include(router.urls)),
]
