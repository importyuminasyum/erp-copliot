from django.urls import path
from rest_framework.routers import SimpleRouter
from .views import Measurements, Topics, summary, processes

router = SimpleRouter()
router.register("measurements", Measurements, basename="measurement")
router.register("reviews", Topics, basename="review")
urlpatterns = [path("processes/", processes), path("summary/", summary), *router.urls]
