# Design Decisions and Tradeoffs

## Constraints That Influenced the Design

- **InvenTree plugin contract:** The plugin must implement `DataExportMixin` and be discoverable via the `inventree_plugins` entry point. Method signatures and return types are fixed by the host. Customization is limited to the mixin hooks (supports_export, filter_queryset, update_headers, export_data) and an optional `ExportOptionsSerializer`.
- **Part-only scope:** The intended consumer (Bellesoft AMS) needs Part-centric data with location-level stock. Supporting other models (BOM, companies) would complicate the UI and the column set; the decision was to support only Part (and subclasses).
- **No extra runtime dependencies:** The plugin avoids adding new dependencies in `pyproject.toml` so it can run in any InvenTree environment that already provides Django, DRF, and InvenTree apps. All part/stock concepts are expressed via existing InvenTree models and APIs.
- **Single Python package:** The codebase is one small package with one plugin class and one serializer. No separate “core library” vs “plugin adapter” split was required for current needs.

---

## Tradeoffs Made and Alternatives Rejected

### Location columns are dynamic and keyed by ID

- **Choice:** Headers include one column per location that has stock, keyed as `location_<location_id>`, sorted by location ID.
- **Alternative:** Fixed set of location columns (e.g. top N by name) or a single “location breakdown” column with structured text.
- **Tradeoff:** Dynamic columns allow any number of locations and keep column semantics clear (one column = one location). Downside: column set and order depend on data (which parts/locations are in the export), so the same “logical” export can have different columns across runs. Consumers must handle variable columns or rely on the `location_*` pattern.
- **Rejected:** Fixed N locations would cap the number of locations or require an arbitrary N; a single text column would push parsing burden onto the AMS.

### Active filter in the plugin vs in the view

- **Choice:** `filter_queryset` always applies `active=True`. Optional “include inactive” is an export option that is applied later in `export_data` (by skipping inactive rows when the option is off).
- **Alternative:** Apply “include inactive” only in `filter_queryset` (no default active filter), or do all filtering in `export_data`.
- **Tradeoff:** Filtering active in the DB reduces rows early (smaller queryset, less serialization). Inactive is still available when the user opts in. The dual place (DB filter + row skip) is documented so maintainers know inactive is allowed only when the option is set.
- **Rejected:** Only filtering in `export_data` would serialize inactive parts whenever the view didn’t filter them, then drop them; that wastes work when “include inactive” is usually false.

### Using the framework’s serializer for part fields

- **Choice:** `export_data` uses the provided `serializer_class(queryset, many=True, exporting=True).data` for pricing and other API fields, and uses the Part ORM for category, stock, and location data.
- **Alternative:** Use only the ORM and duplicate pricing logic, or define a plugin-specific serializer.
- **Tradeoff:** Reusing the serializer keeps pricing (and any other API-only fields) consistent with the rest of InvenTree and avoids duplicating pricing logic. The plugin stays responsible only for extra columns (stock breakdown, location totals) and filtering.
- **Rejected:** A custom serializer would need to stay in sync with InvenTree’s pricing; the provided serializer is the single source of truth for “what the API exposes for Part.”

### Headers mutated in place

- **Choice:** `update_headers` and `export_data` both clear and repopulate the shared `headers` dict passed by the framework.
- **Alternative:** Return a new OrderedDict and let the framework replace headers.
- **Tradeoff:** In-place mutation matches how other InvenTree exporters are described (e.g. BOM exporter) and avoids the framework having to reassign. The contract is “plugin may mutate headers.”
- **Rejected:** Returning a new dict would require the framework to support that pattern; we follow the documented mixin behavior.

### Lazy import of Part in supports_export

- **Choice:** `from part.models import Part` is done inside `supports_export` in a try/except; on import error, return False.
- **Alternative:** Top-level import of Part.
- **Tradeoff:** Plugin can load even when the `part` app is not installed or not in the path (e.g. some test or minimal environments). Slight cost of import on first export support check.
- **Rejected:** Top-level import would make the plugin fail to load in environments without Part, which is stricter than necessary.

---

## Risks or Known Limitations

- **Variable columns:** Different exports (or different part sets) can produce different `location_*` columns. Scripts or AMS logic that assume a fixed column list must either use only the fixed columns or discover location columns by name pattern.
- **Performance:** Large Part querysets cause many DB hits (serializer, part.stock_entries, aggregates per part). There is no prefetch or bulk aggregation optimized for “all locations for all these parts” in one go. For very large exports, time and memory may become an issue.
- **Stock value:** Value is derived from “overall min” price × quantity. It is an estimate only; currency and pricing rules are those of InvenTree. The plugin does not document or enforce a specific pricing source.
- **Order of rows:** Row order follows the serializer/queryset order. The plugin does not sort by part name or ID; if a stable order is required, the view or queryset must enforce it.
- **No schema version:** The column set and semantics are not versioned in the export. Future changes (e.g. new columns) could break consumers that assume the current set; additive changes are preferred and should be documented in release notes.

---

## Future Refactoring Expectations

- **Prefetch / performance:** If exports over large part sets become common, consider prefetching `stock_entries` (or equivalent) and batching location/status aggregates to reduce N+1 and repeated queries. This would stay inside `export_data` or private helpers.
- **Options and columns:** New export options (e.g. “include zero-stock locations”) or new columns (e.g. unit) would be added via `PartExportOptions` and `context`, and by extending the fixed header set and row dict in `export_data` / `update_headers`. Keep backward compatibility by adding optional columns or defaulting new options so existing consumers still see the same shape when they don’t use new features.
- **Tests:** The repo currently has no tests. Adding unit tests for `filter_queryset`, header building, and row logic (with mocked Part/StockItem or a small test DB) would reduce regression risk when refactoring. Integration tests would require an InvenTree test environment.
- **Localization:** If InvenTree or Bellesoft require translated headers or option labels, introduce `_()` (or the host’s i18n mechanism) for user-facing strings; document the change in MODULE.md and API.md.
