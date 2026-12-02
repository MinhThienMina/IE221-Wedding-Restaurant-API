from django.urls import path
from .views import ExtraServiceList, HallList, MenuPackageList

urlpatterns = [
    path("halls/", HallList.as_view()),
    path("menu-packages/", MenuPackageList.as_view()),
    path("extra-services/", ExtraServiceList.as_view()),
]
