"""Custom data exporter for the Bellesoft AMS."""

import logging
from decimal import Decimal
from collections import OrderedDict
from typing import Any

from django.db.models import QuerySet, Sum
from django.db.models.functions import Coalesce
from plugin import InvenTreePlugin
from plugin.mixins import DataExportMixin
from rest_framework import serializers

from stock.status_codes import StockStatus

from . import PLUGIN_VERSION

logger = logging.getLogger(__name__)


class PartExportOptions(serializers.Serializer):
    """Optional export-time settings shown in the UI."""

    include_inactive = serializers.BooleanField(
        default=False,
        help_text="Include inactive parts",
    )
    min_stock = serializers.IntegerField(
        required=False,
        min_value=0,
        help_text="Only export parts with this minimum total stock",
    )


class BellesoftDataExporter(DataExportMixin, InvenTreePlugin):
    """Custom data exporter for the Bellesoft AMS with location-based stock tracking."""

    # Plugin metadata
    TITLE = "Bellesoft Data Exporter"
    NAME = "BellesoftDataExporter"
    SLUG = "bellesoft-data-exporter"
    DESCRIPTION = "Custom data exporter for the Bellesoft AMS"
    VERSION = PLUGIN_VERSION
    AUTHOR = "Bellesoft Systems Inc."
    LICENSE = "MIT"

    # Expose the export options serializer so InvenTree renders it in the dialog
    ExportOptionsSerializer = PartExportOptions

    def supports_export(self, model_class, user, *args, **kwargs) -> bool:  # noqa: ARG002
        """Only offer this exporter for Part-like models."""
        try:
            from part.models import (
                Part,
            )  # Imported lazily so plugin loads without Part present
        except Exception:
            return False

        return issubclass(model_class, Part)

    def update_headers(
        self,
        headers: OrderedDict,
        context: dict,
        **kwargs,  # noqa: ARG002
    ) -> OrderedDict:
        """Expose only the requested columns in a fixed order."""
        # Preserve location headers that may have been added in export_data()
        # (update_headers() can be called after export_data() by the framework)
        location_headers_list = []
        for key, value in headers.items():
            if key.startswith("location_"):
                # Extract location ID from key (e.g., "location_1" -> 1)
                try:
                    loc_id = int(key.split("_", 1)[1])
                except (ValueError, IndexError):
                    loc_id = 0
                location_headers_list.append((loc_id, key, value))

        # Clear and rebuild headers in the provided dict (modify in place)
        headers.clear()
        headers["part_name"] = "Part Name"
        headers["part_id"] = "Part ID"
        headers["category_name"] = "Category Name"
        headers["category_id"] = "Category ID"
        headers["pricing_min"] = "Pricing Min."
        headers["pricing_max"] = "Pricing Max."
        headers["minimum_stock"] = "Minimum Stock"
        headers["total_stock"] = "Total Stock"
        headers["ok_status_stock"] = "OK Status Stock"
        headers["damaged_status_stock"] = "Damaged Status Stock"
        headers["stock_value_total"] = "Stock Value (Total)"
        headers["stock_value_ok"] = "Stock Value (OK)"
        headers["stock_value_damaged"] = "Stock Value (Damaged)"

        # Restore location headers in sorted order (by location ID)
        if location_headers_list:
            location_headers_list.sort(key=lambda x: x[0])
            for _, key, value in location_headers_list:
                headers[key] = value

        return headers

    def filter_queryset(self, queryset: QuerySet) -> QuerySet:
        """Limit to active parts only."""
        return queryset.filter(active=True)

    def export_data(
        self,
        queryset: QuerySet,
        serializer_class: serializers.Serializer,
        headers: OrderedDict,
        context: dict,
        output: Any,  # noqa: ARG002
        **kwargs,
    ) -> list[dict]:
        """Transform queryset rows before writing the file."""
        include_inactive = context.get("include_inactive", False)
        min_stock = context.get("min_stock") or 0

        # Serialize part data once for pricing / status fields exposed by the API.
        serialized = serializer_class(queryset, many=True, exporting=True).data
        # Map PK -> Part instances so we can reuse ORM helpers (stock, category).
        parts = {part.pk: part for part in queryset}

        # Rebuild headers to match our custom set (framework may have passed serializer headers)
        # This ensures only our custom columns + location columns are in the CSV
        custom_headers = OrderedDict()
        custom_headers["part_name"] = "Part Name"
        custom_headers["part_id"] = "Part ID"
        custom_headers["category_name"] = "Category Name"
        custom_headers["category_id"] = "Category ID"
        custom_headers["pricing_min"] = "Pricing Min."
        custom_headers["pricing_max"] = "Pricing Max."
        custom_headers["minimum_stock"] = "Minimum Stock"
        custom_headers["total_stock"] = "Total Stock"
        custom_headers["ok_status_stock"] = "OK Status Stock"
        custom_headers["damaged_status_stock"] = "Damaged Status Stock"
        custom_headers["stock_value_total"] = "Stock Value (Total)"
        custom_headers["stock_value_ok"] = "Stock Value (OK)"
        custom_headers["stock_value_damaged"] = "Stock Value (Damaged)"

        # Collect all unique locations across all parts to add headers upfront
        # This ensures all location columns are in the headers before processing rows
        part_ids = list(parts.keys())
        if part_ids:
            from stock.models import StockItem

            # Get all unique locations that have stock for parts in this queryset
            location_info = (
                StockItem.objects.filter(part__in=part_ids)
                .values("location_id", "location__name")
                .distinct()
            )

            # Collect location headers and sort them by location ID
            location_headers_list = []
            for loc_info in location_info:
                loc_id = loc_info["location_id"] or 0
                loc_name = loc_info["location__name"] or "Unassigned"
                header_key = f"location_{loc_id}"
                location_headers_list.append((
                    loc_id,
                    header_key,
                    f"Location: {loc_name}",
                ))

            # Sort by location ID and add to custom_headers
            location_headers_list.sort(key=lambda x: x[0])
            for _, header_key, header_value in location_headers_list:
                custom_headers[header_key] = header_value

        # Replace the headers dict with our custom headers
        headers.clear()
        headers.update(custom_headers)

        data = []
        for row in serialized:
            part_pk = row.get("pk") or row.get("id")
            part = parts.get(part_pk)
            if part is None:
                continue

            # Optional filtering based on user-supplied options
            if not include_inactive and not row.get("active", True):
                continue

            total_stock = part.total_stock
            if min_stock and total_stock < min_stock:
                continue

            # Grab all stock items (including variant stock) for status breakdowns.
            stock_items = part.stock_entries(include_variants=True)
            ok_stock = stock_items.filter(status=StockStatus.OK.value).aggregate(
                total=Coalesce(Sum("quantity"), Decimal(0))
            )["total"]
            damaged_stock = stock_items.filter(
                status=StockStatus.DAMAGED.value
            ).aggregate(total=Coalesce(Sum("quantity"), Decimal(0)))["total"]

            # Use the overall minimum price to estimate value of each bucket.
            price = getattr(getattr(part, "pricing_data", None), "overall_min", None)
            stock_value_total = price * total_stock if price else None
            stock_value_ok = price * ok_stock if price else None
            stock_value_damaged = price * damaged_stock if price else None

            # Per-location stock totals
            location_totals = (
                stock_items.values("location_id", "location__name")
                .annotate(total=Coalesce(Sum("quantity"), Decimal(0)))
                .filter(total__gt=0)
            )
            location_columns = {}
            for lt in location_totals:
                loc_id = lt["location_id"] or 0
                loc_name = lt["location__name"] or "Unassigned"
                header_key = f"location_{loc_id}"
                # Ensure the header exists so the CSV has a column for this location
                if header_key not in headers:
                    headers[header_key] = f"Location: {loc_name}"
                location_columns[header_key] = lt["total"]

            logger.debug(
                "Exporting part stock by location",
                extra={
                    "part_id": part_pk,
                    "total_stock": total_stock,
                    "locations": location_columns,
                },
            )

            data.append({
                "part_name": part.name,
                "part_id": part_pk,
                "category_name": part.category.name if part.category else None,
                "category_id": part.category_id,
                "pricing_min": row.get("pricing_min"),
                "pricing_max": row.get("pricing_max"),
                "minimum_stock": part.minimum_stock,
                "total_stock": total_stock,
                "ok_status_stock": ok_stock,
                "damaged_status_stock": damaged_stock,
                "stock_value_total": stock_value_total,
                "stock_value_ok": stock_value_ok,
                "stock_value_damaged": stock_value_damaged,
                **location_columns,
            })

        return data
