from django.db.models import BigIntegerField
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import filters, serializers
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from apps.catalog.models import ExtraService, Hall, MenuPackage
from apps.catalog.services.catalog import active_items
from .serializers import ExtraServiceSerializer, HallSerializer, MenuPackageSerializer


class CatalogList(ListAPIView):
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "code"]
    ordering_fields = ["name"]
    price_key = None

    def get_queryset(self):
        qs = super().get_queryset()
        if self.price_key:
            return qs.annotate(price=Cast(KeyTextTransform(self.price_key, "price_config"), BigIntegerField()))
        tables = self.request.query_params.get("tables")
        if tables is not None:
            size = serializers.IntegerField(min_value=1).run_validation(tables)
            qs = qs.filter(min_tables__lte=size, max_tables__gte=size)
        return qs


@extend_schema(
    tags=["Danh mục"],
    summary="Danh sách sảnh tiệc đang hoạt động",
    parameters=[
        OpenApiParameter(
            name="tables",
            type=OpenApiTypes.INT,
            location=OpenApiParameter.QUERY,
            description="Lọc sảnh có sức chứa phù hợp số bàn (>= 1).",
        ),
    ],
)
class HallList(CatalogList):
    permission_classes = [AllowAny]
    serializer_class = HallSerializer
    queryset = active_items(Hall)


@extend_schema(tags=["Danh mục"], summary="Danh sách gói thực đơn đang hoạt động")
class MenuPackageList(CatalogList):
    price_key = "base_price_per_table"
    ordering_fields = ["price", "name"]
    permission_classes = [AllowAny]
    serializer_class = MenuPackageSerializer
    queryset = active_items(MenuPackage)


@extend_schema(tags=["Danh mục"], summary="Danh sách dịch vụ cộng thêm đang hoạt động")
class ExtraServiceList(CatalogList):
    price_key = "unit_price"
    ordering_fields = ["price", "name"]
    permission_classes = [AllowAny]
    serializer_class = ExtraServiceSerializer
    queryset = active_items(ExtraService)
