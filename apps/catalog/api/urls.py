from django.urls import path
from .views import ExtraServiceList, HallList, MenuPackageList

from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny

urlpatterns = [
    path("halls/", HallList.as_view()),
    path("menu-packages/", MenuPackageList.as_view()),
    path("extra-services/", ExtraServiceList.as_view()),
]
for route, view in [("halls", HallList), ("menu-packages", MenuPackageList), ("extra-services", ExtraServiceList)]:
    urlpatterns.append(path(f"{route}/<int:pk>/", RetrieveAPIView.as_view(
        queryset=view.queryset, serializer_class=view.serializer_class, permission_classes=[AllowAny]
    )))
