from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.catalog.services.catalog import active_items
from .serializers import ExtraServiceSerializer, HallSerializer, MenuPackageSerializer


class HallList(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = HallSerializer
    queryset = active_items(Hall)


class MenuPackageList(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = MenuPackageSerializer
    queryset = active_items(MenuPackage)


class ExtraServiceList(ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = ExtraServiceSerializer
    queryset = active_items(ExtraService)
