# Architecture and Data Flow

## Major Layers or Components

```
┌──────────────────────────────────────────────────────────────────┐
│  InvenTree host                                                   │
│  • Plugin registry (entry points)                                 │
│  • Export API / UI (queryset, format, download)                   │
│  • Part list views, filters, permissions                         │
└─────────────────────────────┬────────────────────────────────────┘
                              │
                              │  calls mixin methods in order
                              ▼
┌──────────────────────────────────────────────────────────────────┐
│  Bellesoft Data Exporter (this plugin)                            │
│  • supports_export(model_class, user, ...)                        │
│  • filter_queryset(queryset)                                      │
│  • update_headers(headers, context)                              │
│  • export_data(queryset, serializer_class, headers, context, …)  │
│  • PartExportOptions (serializer for context)                     │
└─────────────────────────────┬────────────────────────────────────┘
                              │
                              │  reads Part, StockItem, category, pricing
                              ▼
┌──────────────────────────────────────────────────────────────────┐
│  InvenTree domain models (Django ORM)                             │
│  • part.models.Part                                               │
│  • stock.models.StockItem, Location                              │
│  • stock.status_codes.StockStatus                                 │
│  • API serializer (provided by framework)                         │
└──────────────────────────────────────────────────────────────────┘
```

- **Host layer:** Owns HTTP, auth, plugin loading, and the export workflow (which exporter, format, filename). It does not know the Bellesoft column set or options.
- **Plugin layer:** Owns “Bellesoft” export semantics: model support, default filter, header set, row shape, and optional filters from context. It does not own persistence or file writing.
- **Domain layer:** InvenTree’s Part, StockItem, and related models. The plugin uses them read-only.

---

## Dependency Direction

- **InvenTree → plugin:** The host depends on the plugin only via the entry point and the DataExportMixin interface. No host code imports plugin internals.
- **Plugin → InvenTree:** The plugin depends on Django, DRF, `plugin` (InvenTreePlugin, DataExportMixin), and lazily on `part.models.Part` and `stock.models.StockItem` / `stock.status_codes.StockStatus`. Dependency is toward the host and its apps, not the reverse.

There are no plugin-to-plugin dependencies. The plugin does not depend on other InvenTree plugins.

---

## Typical Request / Event Lifecycle

1. **User initiates export** (e.g. from Part list view, chooses format and exporter “Bellesoft Data Exporter”).
2. **Framework** resolves the Part list queryset (filters, search, permissions) and asks the plugin `supports_export(Part, user, ...)` → True.
3. **Export dialog** shows fields from `PartExportOptions`; user submits options → framework puts them in `context` (e.g. `include_inactive`, `min_stock`).
4. **Queryset:** Framework calls `filter_queryset(queryset)` → plugin returns `queryset.filter(active=True)`.
5. **Headers:** Framework may call `update_headers(headers, context)`. Plugin replaces `headers` with fixed columns + dynamic `location_*` (or preserves existing location headers if already set). Framework may call this before or after step 6 depending on implementation.
6. **Data:** Framework calls `export_data(queryset, serializer_class, headers, context, output, **kwargs)`. Plugin:
   - Serializes queryset with `serializer_class` for API fields.
   - Discovers all locations with stock for these parts; ensures `headers` contains fixed + `location_*` columns.
   - For each part: applies include_inactive and min_stock, computes totals and per-location quantities, appends one row dict.
   - Returns list of row dicts; may have mutated `headers` again so it matches rows.
7. **Output:** Framework converts the list of dicts to the chosen format (e.g. CSV), writes to a file or stream, and returns the response (e.g. download).

No background jobs or queues in the plugin; execution is synchronous in the request that triggered the export.

---

## Where State Lives

- **No persistent plugin state.** The plugin does not write to the database or to files. It does not keep in-memory state across requests.
- **Per-export state:** Only the arguments to the current export: `queryset`, `headers`, `context`, and the serializer class. The plugin mutates the `headers` dict in place; the framework owns that dict and the returned list of rows.
- **InvenTree state:** Part, StockItem, category, and pricing data live in the host’s database. The plugin reads them via the ORM and the provided serializer.

---

## Where Side Effects Occur

- **Database reads:** In `export_data` (and indirectly in `filter_queryset`), the plugin and the serializer perform SELECTs. No INSERT/UPDATE/DELETE.
- **Mutation of `headers`:** Both `update_headers` and `export_data` clear and repopulate the passed `headers` dict. The framework is responsible for passing a dict it is willing to have modified.
- **Logging:** `logger.debug(...)` in `export_data` for each part row; side effect is log output only.
- **File I/O and HTTP:** Done by the framework after the plugin returns; the plugin does not perform them.

---

## Flow Diagram (Export Data Path)

```
User picks "Bellesoft Data Exporter" and options
         │
         ▼
┌─────────────────────┐
│ supports_export     │  → True for Part
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ filter_queryset     │  → queryset.filter(active=True)
└──────────┬──────────┘
           ▼
┌─────────────────────┐
│ update_headers      │  → fixed columns + location_* (or preserve existing)
└──────────┬──────────┘
           ▼
┌─────────────────────┐     ┌──────────────────────────────┐
│ export_data         │────▶│ serializer_class(queryset)   │
│                     │     │ parts = {pk: part}           │
│                     │     │ location_* from StockItem    │
└──────────┬──────────┘     └──────────────────────────────┘
           │
           │  for each part:
           │    include_inactive? min_stock? → skip or
           │    stock_entries, OK/Damaged agg, pricing_data, location_totals
           │    → one row dict
           ▼
┌─────────────────────┐
│ list[dict]          │  → framework writes CSV/file, responds
└─────────────────────┘
```

This describes the intended flow; actual call order of `update_headers` vs `export_data` is determined by the InvenTree export implementation. The plugin is written so that either order works (e.g. by preserving or repopulating `location_*` headers in both methods).
