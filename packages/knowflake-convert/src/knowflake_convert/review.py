"""Selective local Docling second opinions for disputed pages (Spec 0006 C3, Plan step 3).

Docling loads lazily, only when the first page needs review, from explicitly staged local layout and
table models on CPU with OCR, remote services and enrichments off; the loaded pipeline serves every later
dispute of the same conversion. Each call covers one physical page of the same in-memory snapshot. A
returned opinion is evidence to check against PDFium's positioned native text, never a replacement.
"""

import io
from collections import Counter
from importlib.metadata import version

from .inspection import InspectionError, _words

_SLACK = 1.0  # points a native span centre may sit outside the opinion's box
_LAYOUT_MODEL = "docling-project/docling-layout-heron"
_TABLE_MODEL = "docling-project/docling-models:model_artifacts/tableformer/accurate"


class Reviewer:
    def __init__(self, data, artifacts_path):
        self.data, self.artifacts_path, self.converter = data, artifacts_path, None

    @property
    def engine(self):
        """Report entry once Docling has been used, else None."""
        if self.converter is None:
            return None
        return {"name": "docling", "version": version("docling"), "models": [_LAYOUT_MODEL, _TABLE_MODEL]}

    def _load(self):
        if self.artifacts_path is None:
            raise InspectionError("docling_unavailable")
        try:
            from docling.datamodel.accelerator_options import (
                AcceleratorDevice,
                AcceleratorOptions,
            )
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions
            from docling.document_converter import DocumentConverter, PdfFormatOption
        except ImportError:
            raise InspectionError("cpu_unavailable") from None
        options = PdfPipelineOptions(
            artifacts_path=self.artifacts_path,  # local models only: Docling never downloads with this set
            do_ocr=False, do_table_structure=True, enable_remote_services=False,
            do_picture_description=False, do_picture_classification=False, do_chart_extraction=False,
            do_code_enrichment=False, do_formula_enrichment=False,
            accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU))
        try:
            converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
            converter.initialize_pipeline(InputFormat.PDF)
        except Exception:
            raise InspectionError("docling_unavailable") from None  # a required model could not be loaded
        self.converter = converter
        return converter

    def review(self, number, native):
        """Supported [(text, pdf box, native byte ranges)] in reading order for physical page ``number``, or
        None when the completed opinion cannot resolve the page. A call without a result is fatal."""
        converter = self.converter or self._load()
        from docling_core.types.io import DocumentStream
        try:
            result = converter.convert(DocumentStream(name="source.pdf", stream=io.BytesIO(self.data)),
                                            page_range=(number, number))
            document = result.document
            if str(getattr(result.status, "value", result.status)) not in ("success", "partial_success") \
                    or number not in document.pages:
                raise ValueError("no opinion for the page")
        except Exception:
            raise InspectionError("docling_failed") from None
        try:
            return _supported(document, number, native)
        except Exception:
            return None  # an opinion whose shape cannot be checked supports nothing


def _supported(document, number, native):
    from docling_core.types.doc.base import CoordOrigin
    from docling_core.types.doc.common.content_layer import ContentLayer
    from docling_core.types.doc.items.text import TextItem

    box = native.page_box
    size = document.pages[number].size
    if (box is None or native.rotation != 0 or abs(size.width - (box[2] - box[0])) > 0.01
            or abs(size.height - (box[3] - box[1])) > 0.01):
        return None
    text = native.text
    spans = [s for s in native.spans if s["box"] is not None]
    if not spans or len(spans) != len(native.spans):
        return None  # unpositioned native text cannot be checked against the opinion
    columns = _columns(spans)
    claimed, result, previous = set(), [], None
    for item, _ in document.iterate_items(page_no=number, included_content_layers=set(ContentLayer)):
        if not isinstance(item, TextItem):
            return None  # tables and pictures are not resolved here
        if not item.text.strip():
            continue
        provs = [p for p in item.prov if p.page_no == number]
        if len(provs) != 1 or len(item.prov) != 1:
            return None
        b = provs[0].bbox
        if b.coord_origin != CoordOrigin.BOTTOMLEFT:
            b = b.to_bottom_left_origin(size.height)
        left, bottom, right, top = box[0] + b.l, box[1] + b.b, box[0] + b.r, box[1] + b.t
        inside = [i for i, s in enumerate(spans) if i not in claimed
                  and left - _SLACK <= (s["box"][0] + s["box"][2]) / 2 <= right + _SLACK
                  and bottom - _SLACK <= (s["box"][1] + s["box"][3]) / 2 <= top + _SLACK]
        native_chars = Counter(c for i in inside for c in _slice(text, spans[i]["byte_range"]) if not c.isspace())
        if native_chars != Counter(c for c in item.text if not c.isspace()) or _words(item.text) not in _words(text):
            return None  # the opinion's text is not the native text at its position
        hit = {_column(columns, spans[i]["box"]) for i in inside}
        if len(hit) != 1:
            return None  # fused across a measured gutter: no column assignment
        position = (hit.pop(), -top)
        if previous is not None and position < previous:
            return None  # not one column at a time, top-down
        previous = position
        claimed.update(inside)
        ranges = [spans[i]["byte_range"] for i in sorted(inside)]
        result.append((item.text, [left, bottom, right, top], ranges))
    if len(claimed) != len(spans) or not result:
        return None  # native text the opinion does not account for
    return result


def _slice(text, byte_range):
    return text.encode("utf-8")[byte_range[0]:byte_range[1]].decode("utf-8")


def _columns(spans):
    """Merged x ranges of native spans split at gaps wider than the tallest span."""
    # shortcut: a gap wider than one line height is read as a gutter; revisit for tightly set columns
    gap = max(s["box"][3] - s["box"][1] for s in spans)
    columns = []
    for s in sorted(spans, key=lambda s: s["box"][0]):
        if columns and s["box"][0] - columns[-1][1] <= gap:
            columns[-1][1] = max(columns[-1][1], s["box"][2])
        else:
            columns.append([s["box"][0], s["box"][2]])
    return columns


def _column(columns, box):
    centre = (box[0] + box[2]) / 2
    return next(i for i, (left, right) in enumerate(columns) if left <= centre <= right)
