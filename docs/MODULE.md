# Module: `bellesoft_data_exporter`

## Why This Module Exists

The package exists to provide a single InvenTree data-export plugin that outputs Part data in a shape suitable for Bellesoft AMS: fixed columns (part, category, pricing, stock totals, status breakdown, stock value) plus **dynamic per-location stock columns**. InvenTree’s generic exporter does not offer this column set or the optional filters (minimum stock, include inactive), so this plugin fills that gap without modifying InvenTree itself.

---

## Core Responsibility

- **Register** as an InvenTree plugin that implements the Data Export mixin.
- **Restrict** export to Part (and subclasses) and to active parts by default.
- **Define** export-time options (include inactive, minimum stock) and expose them via a DRF serializer used in the export dialog.
- **Produce** a deterministic set of headers: fixed columns plus one column per location that has stock (keyed as `location_<id>`, sorted by location ID).
- **Produce** one row per (filtered) part: part/category/pricing fields, stock totals, OK/Damaged breakdown, stock value estimates, and per-location quantities aligned with the headers.

The module is the only place that knows the exact column names and semantics for this exporter; the host only sees headers and a list of row dicts.

---

## What It Owns Versus What It Delegates

| Owns | Delegates |
|------|-----------|
| Plugin metadata (title, slug, version, etc.) | Plugin discovery and lifecycle → InvenTree |
| Decision to support only Part-like models | Queryset construction and list/view filtering → InvenTree |
| Default filter `active=True` in `filter_queryset` | Serialization of Part API fields (e.g. pricing) → provided `serializer_class` |
| Exact header set (fixed + `location_*`) and their order | Part model, category, `total_stock`, `minimum_stock` → InvenTree `part` app |
| Logic to gather locations and per-location totals | Stock items, locations, status codes → InvenTree `stock` app |
| Optional row filtering from `context` (include_inactive, min_stock) | Writing the file and download → InvenTree export pipeline |
| `PartExportOptions` field definitions and validation | User/request and export format selection → InvenTree |

The module does **not** own the Part or StockItem models, the export file format (CSV/etc.), or the HTTP/API layer; it only transforms a Part queryset and context into headers and rows.

---

## What It Intentionally Does Not Handle

- **Other models:** Only Part (and subclasses). No BOM, stock item, or company export.
- **Authentication/authorization:** Assumes the framework has already enforced access; no permission checks inside the plugin.
- **File I/O or format:** Does not write files or choose CSV vs XLSX; returns a list of dicts. The framework turns that into a file.
- **Persistence or configuration:** No plugin-specific DB tables or config files. Options are per-export via `context`.
- **Localization:** Header labels and option help text are not translated (no `_()` used).
- **Custom location ordering:** Location columns are ordered by location ID only, not by name or user-defined order.

---

## How Other Code Is Expected to Interact With It

- **InvenTree plugin loader:** Discovers the plugin via the `inventree_plugins` entry point (`BellesoftDataExporter = bellesoft_data_exporter.core:BellesoftDataExporter`). No other code should instantiate the plugin directly in normal operation.
- **InvenTree export pipeline:** Calls the mixin methods in the order described in ARCHITECTURE.md; the plugin must respect the `DataExportMixin` contract (signatures and return types for `supports_export`, `filter_queryset`, `update_headers`, `export_data`).
- **Callers of `export_data`:** Pass a Part queryset, the serializer class provided by the framework, the shared `headers` dict, and a `context` that may contain `include_inactive` and `min_stock`. The plugin mutates `headers` and returns the row list; callers should not rely on `headers` or serializer behavior before the call.
- **Consumers of the CSV/file:** Downstream systems (e.g. Bellesoft AMS) can rely on the fixed column names and the `location_<id>` pattern; the module does not expose a separate schema document.

**Stability:** The public surface is the plugin class and its mixin methods plus `PartExportOptions`. Internal helpers (if any) are implementation detail; new developers should extend behavior via overrides or new options rather than calling internal functions from outside the package.
