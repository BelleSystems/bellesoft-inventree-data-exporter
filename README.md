# Bellesoft Data Exporter

Custom InvenTree plugin that exports Part data in a format suitable for the **Bellesoft AMS** (Asset Management System), with location-based stock columns and optional filters.

## What Problem This Project Solves

InvenTree’s built-in export uses the API serializer and does not provide:

- A fixed, AMS-friendly column set (part, category, pricing, stock totals, status breakdown, stock value, per-location quantities).
- Optional export-time filters (e.g. minimum stock, include inactive parts).

This plugin adds a **Part-only** data exporter that:

- Exposes a fixed column set plus **dynamic location columns** (one column per location that has stock).
- Optionally filters by minimum total stock and by active/inactive parts.
- Produces CSV (or other tabulated formats) that downstream systems (e.g. Bellesoft AMS) can consume.

## Intended Users and Systems

- **Users:** Operators or integrators who export Part data from InvenTree for use in Bellesoft AMS or similar systems.
- **Systems:** Bellesoft AMS or any consumer that expects part metadata, stock totals, status breakdown, stock value, and per-location quantities in a tabular file.

**Assumption:** The plugin is used inside an existing InvenTree instance; it does not run standalone.

## Installation

### Web Interface via 

- Navigate to your InvenTree's **Admin Center** and go to the **Plugin Settings** view.
- Select **Install Plugin**
- Fill in the form and install.  
  **Package Name:** `inventree-bellesoft-data-exporter`  
  **Source URL:** `git+https://github.com/BelleSystems/bellesoft-inventree-data-exporter`
- Enable the plugin once installed.

### Command Line

You may also install via terminal inside the InvenTree instance.

```bash
pip install inventree-bellesoft-data-exporter
```

InvenTree will automatically detect it and show the plugin in the **Plugin Settings** view. Enable the plugin. No extra configuration is required for basic use.

## Usage

From the InvenTree Parts list (or a Part list view), use the export action and select **BellesoftDataExporter**, then export. The downloaded file will contain the fixed columns plus one column per location that has stock for the exported parts.

---

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  InvenTree (host)                                                │
│  ┌─────────────────────┐    ┌─────────────────────────────────┐ │
│  │  API / Export UI     │───▶│  DataExportMixin (framework)    │ │
│  └─────────────────────┘    └──────────────┬──────────────────┘ │
│                                            │                     │
│                                            ▼                     │
│  ┌─────────────────────────────────────────────────────────────┐│
│  │  BellesoftDataExporter (this plugin)                         ││
│  │  • supports_export  • filter_queryset  • update_headers      ││
│  │  • export_data (core: rows + location columns)               ││
│  └─────────────────────────────────────────────────────────────┘│
│                                            │                     │
│                                            ▼                     │
│  ┌─────────────────────┐    ┌─────────────────────────────────┐ │
│  │  Part model,        │    │  PartExportOptions (DRF           │ │
│  │  StockItem,         │    │  serializer for export dialog)    │ │
│  │  StockStatus, etc.  │    └─────────────────────────────────┘ │
│  └─────────────────────┘                                        │
└─────────────────────────────────────────────────────────────────┘
```

**Major components:**

1. **Plugin entry point** (`bellesoft_data_exporter.core.BellesoftDataExporter`) — Single plugin class implementing InvenTree’s `DataExportMixin` contract.
2. **Export options** (`PartExportOptions`) — DRF serializer defining the export dialog fields (`include_inactive`, `min_stock`); values are passed in `context` to `export_data` and `update_headers`.
3. **Core logic** — Implemented in the plugin class: queryset filtering, header definition (fixed columns + dynamic `location_*`), and row generation (part + category + pricing + stock totals + status breakdown + stock value + per-location quantities).

There is no separate service layer or persistence; the plugin is stateless and runs in-process with InvenTree.

---

## Main Execution and Data Flow

1. **Discovery:** InvenTree loads plugins via the `inventree_plugins` entry point and registers this one as an exporter.
2. **Export support:** When the user starts an export, the framework calls `supports_export(model_class, user, ...)`. This plugin returns `True` only for InvenTree’s `Part` (or subclasses).
3. **Options:** If the user picks this exporter, the UI shows options from `PartExportOptions`; the submitted values are stored in the export `context`.
4. **Queryset:** The framework applies list/view filters, then calls `filter_queryset(queryset)`. The plugin restricts to `active=True`.
5. **Headers:** The framework may call `update_headers(headers, context)`. The plugin replaces headers with a fixed set plus dynamic `location_<id>` columns (order preserved; location columns sorted by ID).
6. **Data:** The framework calls `export_data(queryset, serializer_class, headers, context, output, **kwargs)`. The plugin:
   - Uses the provided serializer only for pricing (and any other API fields it needs).
   - Builds part–location aggregates from `StockItem` and attaches per-location columns.
   - Applies optional filters from `context` (`include_inactive`, `min_stock`).
   - Returns a list of dicts (one per row) whose keys match the headers.
7. **Output:** The framework writes the returned rows to the chosen format (e.g. CSV) and delivers the file to the user.

**State:** No plugin state is persisted. All inputs come from the queryset, `context`, and InvenTree models. Side effects are limited to database reads.

---

## Key External Dependencies

| Dependency | Role |
|------------|------|
| **InvenTree** | Host app; provides plugin loader, `DataExportMixin`, API, and models. |
| **Django** | ORM and request lifecycle. |
| **django-rest-framework** | Serializers used for export options and for part data in `export_data`. |
| **InvenTree `part` app** | `Part` model (and category, pricing). |
| **InvenTree `stock` app** | `StockItem`, location, and `stock.status_codes.StockStatus`. |

The plugin does not add its own runtime dependencies in `pyproject.toml`; it relies on the InvenTree environment. Python 3.9+.

---

## Suggested Reading Order for New Developers

1. **This README** — Problem, architecture, and data flow.
2. **`docs/ARCHITECTURE.md`** — Layers, lifecycle, and where state/side effects live.
3. **`docs/MODULE.md`** — Why the package exists, what it owns vs delegates.
4. **`bellesoft_data_exporter/core.py`** — Single file containing the plugin and options serializer; read in order: `PartExportOptions` → `BellesoftDataExporter` (metadata, then `supports_export` → `filter_queryset` → `update_headers` → `export_data`).
5. **`docs/API.md`** — Contract of each method and of `PartExportOptions`.
6. **`docs/DESIGN.md`** — Design choices, tradeoffs, and limitations.
7. [**InvenTree docs:**](https://docs.inventree.org/en/stable/) [Data Export Mixin](https://docs.inventree.org/en/stable/plugins/mixins/export/) for the framework contract.