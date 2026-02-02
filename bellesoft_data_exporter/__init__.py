# -*- coding: utf-8 -*-
"""
Bellesoft Data Exporter — InvenTree plugin for Part export to Bellesoft AMS.

This package provides a single data-export plugin that outputs Part data with
fixed columns (part, category, pricing, stock totals, status breakdown, stock value)
and dynamic per-location stock columns. Export options (include inactive, min stock)
are exposed via PartExportOptions and applied at export time.

See repository docs/ for: MODULE.md (responsibility, boundaries), API.md (interface
contract), ARCHITECTURE.md (layers, data flow), DESIGN.md (decisions, tradeoffs).
"""

PLUGIN_VERSION = "0.1.0"
