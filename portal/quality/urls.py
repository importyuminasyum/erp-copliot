from django.urls import path
from rest_framework.routers import SimpleRouter
from .insights import inspection_flow
from .views import Measurements, Topics, summary, processes

router = SimpleRouter()
router.register("measurements", Measurements, basename="measurement")
router.register("reviews", Topics, basename="review")
urlpatterns = [path('inspection-flow/', inspection_flow), path("processes/", processes), path("summary/", summary), *router.urls]
