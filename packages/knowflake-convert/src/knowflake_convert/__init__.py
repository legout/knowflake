"""Inspect local PDFs offline before converting them for Knowflake."""

from .inspection import InspectionError, inspect_pdf

__all__ = ["InspectionError", "inspect_pdf"]
