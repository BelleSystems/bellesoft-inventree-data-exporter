# Interface and API Documentation

This document describes the **intent**, **usage**, and **contract** of the plugin’s public interface: the exporter class and the export-options serializer. The framework contract (DataExportMixin) is summarized where the plugin implements it.

---

## Why These Abstractions Exist

- **`BellesoftDataExporter`:** InvenTree requires a single plugin class that implements the Data Export mixin so it can discover, register, and invoke the exporter in a uniform way. This class is the only extension point for “Bellesoft-style” Part export.
- **`PartExportOptions`:** The mixin allows custom options via an `ExportOptionsSerializer`. Defining a DRF serializer is the supported way to add export-time options (include inactive, min stock) and have them rendered in the UI and passed in `context`.

---

## `PartExportOptions` (DRF Serializer)

Used as `BellesoftDataExporter.ExportOptionsSerializer`. Instantiated by the framework; the plugin does not call it directly. Values end up in the export `context` dict.

| Field | Type | Purpose |
|-------|------|---------|
| `include_inactive` | `BooleanField`, default `False` | If `True`, rows for inactive parts are included; otherwise they are skipped in `export_data`. |
| `min_stock` | `IntegerField`, optional, `min_value=0` | If set, parts with `total_stock < min_stock` are excluded from the export. |

**Caller (framework) responsibilities:** Provide valid form/JSON input. No guarantees are stated about missing keys; the plugin uses `context.get("include_inactive", False)` and `context.get("min_stock") or 0`.

**Return guarantees:** Standard DRF serializer: validated data and validation errors. The plugin only consumes the validated values from `context`.

**Failure/errors:** Validation errors are handled by the framework; the plugin assumes `context` contains either the defaults above or the user’s choices.

---

## `BellesoftDataExporter`

Implements `DataExportMixin` and `InvenTreePlugin`. One instance is used by the framework. All methods below are part of the mixin contract unless noted.

---

### `supports_export(self, model_class, user, *args, **kwargs) -> bool`

- **Purpose:** Tell the framework whether this exporter can be used for the given model. This plugin only supports Part-like models.
- **Expected behavior:** Returns `True` if `model_class` is or subclasses InvenTree’s `Part`; otherwise `False`. Uses a lazy import of `Part` so the plugin can load even when the `part` app is not present (e.g. in some test environments).
- **Caller responsibilities:** Pass the same `model_class` that will be exported. `user` is accepted but not used.
- **Return guarantees:** Boolean. No side effects.
- **Failure/errors:** If importing `part.models.Part` raises, returns `False` (exporter is not offered for that model).

---

### `filter_queryset(self, queryset: QuerySet) -> QuerySet`

- **Purpose:** Restrict the queryset before export. This plugin enforces “active parts only” at the DB level.
- **Expected behavior:** Returns `queryset.filter(active=True)`. Applied by the framework after list/view filters.
- **Caller responsibilities:** Pass a Part (or subclass) QuerySet. The plugin does not check model type.
- **Return guarantees:** New or chained queryset; original is not mutated. Same model as input.
- **Failure/errors:** If `active` is not a field on the model, Django will raise; the plugin does not catch it.

---

### `update_headers(self, headers: OrderedDict, context: dict, **kwargs) -> OrderedDict`

- **Purpose:** Set the export column set and order. Replaces headers with the fixed Bellesoft columns plus dynamic `location_<id>` columns, so the file has a stable, predictable shape.
- **Expected behavior:**
  - Extracts any existing keys starting with `location_` (with `location_<id>` pattern), then clears `headers`.
  - Fills `headers` with fixed keys in a defined order (part_name, part_id, category_name, category_id, pricing_min, pricing_max, minimum_stock, total_stock, ok_status_stock, damaged_status_stock, stock_value_total, stock_value_ok, stock_value_damaged).
  - Re-adds location columns sorted by numeric `id`.
  - Returns the same `headers` dict (modified in place).
- **Caller responsibilities:** Pass the same `headers` dict that will be used when writing the export. May be called after `export_data`; the plugin preserves any `location_*` entries already present so ordering stays consistent.
- **Return guarantees:** The returned object is the same `headers` instance, updated in place. Keys are string column keys; values are display labels.
- **Failure/errors:** If a `location_*` key does not match `location_<int>`, that key is skipped (loc_id treated as 0). No other validation.

---

### `export_data(self, queryset, serializer_class, headers, context, output, **kwargs) -> list[dict]`

- **Purpose:** Turn the Part queryset into export rows: one dict per (filtered) part, with keys matching the plugin’s header set (fixed + `location_*`).
- **Expected behavior:**
  1. Reads `include_inactive` and `min_stock` from `context`.
  2. Serializes the queryset with `serializer_class(queryset, many=True, exporting=True).data` for pricing and other API fields.
  3. Builds a part pk → Part instance map from `queryset`.
  4. Determines all locations that have stock for these parts; adds `location_<id>` headers to `headers` (and to an internal header dict) in ID order.
  5. For each serialized row: resolves the Part, applies optional filters (skip if inactive and not include_inactive; skip if total_stock < min_stock), then computes per-part aggregates (OK/Damaged stock, stock value estimates, per-location totals) and builds one dict. Appends it to the result list.
  6. Replaces `headers` with the plugin’s full header set (fixed + location columns) so the file and row keys match.
  7. Returns the list of row dicts.
- **Caller responsibilities:** Pass a Part queryset, the serializer class provided by the framework for this export, the shared `headers` dict, and `context` (with optional `include_inactive`, `min_stock`). Accept that `headers` is mutated.
- **Return guarantees:** List of dicts; each dict has the same keys as the final `headers`. Missing optional values (e.g. no price) may be `None`. Order of rows follows the serialized order (queryset order). No rows for parts filtered out by include_inactive or min_stock.
- **Failure/errors:** Propagates DB errors (e.g. missing relations). If `part.category` or `part.pricing_data` is missing, the code uses getattr/defaults; no explicit handling for missing `stock_entries` or status enums beyond normal ORM behavior. The `output` argument is not used; it is part of the mixin signature.

---

## Stability Expectations

- **Stable:** Plugin class name, mixin method names and signatures, and the meaning of the fixed column keys and of `location_<id>`. Export options field names (`include_inactive`, `min_stock`) and their semantics. These should not change in breaking ways without a major version.
- **May change:** Header display labels (e.g. “Part Name” vs “Part name”), order of fixed columns (with care for existing consumers), addition of new optional columns or options, and internal implementation (e.g. how location headers are collected). New options or columns should remain additive where possible.
