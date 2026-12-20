"""Layout contract on synthetic, unbookmarked PDFs with hand-positioned objects."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2

from knowflake_convert.analysis import analyze_pdf
from test_inspection import make_pdf


def stream(data, extra=b''):
    data = data.encode('ascii')
    return b'<< /Length %d ' % len(data) + extra + b' >>\nstream\n' + data + b'\nendstream'


def layout_pdf(content, *, crop=None, rotation=0, form_depth=0, widget=False, form_matrix=b'',
               form_content='/Im1 Do', widget_rect=b'/Rect [20 20 100 40] ', inherit_media=False, inherit_crop=False):
    """One 200-point page with optional nested form matrices."""
    objects = [None, None, b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\nstream\n\xff\x00\x00\nendstream']

    def add(data):
        objects.append(data)
        return len(objects)

    child = None
    for _ in range(form_depth):
        body = form_content if child is None else '/Fm Do'
        resources = b'/Resources << /XObject << /Im1 4 0 R' + (b' /Fm %d 0 R' % child if child else b'') + b' >> >>'
        child = add(stream(body, b'/Type /XObject /Subtype /Form /BBox [0 0 200 200] ' + form_matrix + resources))
    resources = b'/Font << /F1 3 0 R >> /XObject << /Im1 4 0 R' + (b' /Fm %d 0 R' % child if child else b'') + b' >>'
    data = add(stream(content))
    annots = b''
    field = None
    if widget:
        field = add(b'<< /Type /Annot /Subtype /Widget /FT /Tx /T (private) ' + widget_rect + b'/F 4 >>')
        annots = b' /Annots [%d 0 R]' % field
    crop_box = b' /CropBox [%s]' % ' '.join(map(str, crop)).encode() if crop else b''
    media = b'/MediaBox [0 0 200 200] '
    page = add(b'<< /Type /Page /Parent 2 0 R ' + (b'' if inherit_media else media) + b'/Rotate %d /Resources << ' % rotation + resources + b' >> /Contents %d 0 R' % data + (b'' if inherit_crop else crop_box) + annots + b' >>')
    objects[1] = b'<< /Type /Pages ' + (media if inherit_media else b'') + (crop_box if inherit_crop else b'') + b' /Count 1 /Kids [%d 0 R] >>' % page
    objects[0] = b'<< /Type /Catalog /Pages 2 0 R' + (b' /AcroForm << /Fields [%d 0 R] >>' % field if field else b'') + b' >>'
    result = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(b'%d 0 obj\n' % number + obj + b'\nendobj\n')
    xref = len(result)
    result.extend(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for offset in offsets[1:]:
        result.extend(b'%010d 00000 n \n' % offset)
    result.extend(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref))
    return bytes(result)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'layout.pdf'

    def analyze(self, data):
        self.path.write_bytes(data)
        return analyze_pdf(self.path)

    def assert_box(self, actual, expected):
        self.assertEqual(len(actual), 4)
        for a, e in zip(actual, expected, strict=True):
            self.assertAlmostEqual(a, e, delta=0.001)

    def test_tiles_duplicate_fractional_clipping_and_rotation(self):
        # Two adjacent 80 x 100 tiles, with the first repeated. Off-page strips
        # add 0.25 x 100; the outside image contributes nothing.
        content = ('q 80 0 0 100 0 0 cm /Im1 Do Q '
                   'q 80 0 0 100 80 0 cm /Im1 Do Q '
                   'q 80 0 0 100 0 0 cm /Im1 Do Q '
                   'q 80 0 0 100 40 0 cm /Im1 Do Q '
                   'q 10 0 0 100 199.75 0 cm /Im1 Do Q '
                   'q 10 0 0 10 210 210 cm /Im1 Do Q')
        report = self.analyze(layout_pdf(content, rotation=90))
        page = report['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assert_box(page['page_box'], [0, 0, 200, 200])
        images = [r for r in page['regions'] if r['kind'] == 'image']
        self.assertEqual(len(images), 5)
        self.assertEqual([r['evidence']['source'] for r in images], ['image_object'] * 5)
        for region, expected in zip(images, ([0, 0, 80, 100], [0, 0, 80, 100], [40, 0, 120, 100], [80, 0, 160, 100], [199.75, 0, 200, 100]), strict=True):
            self.assert_box(region['box'], expected)
        self.assertAlmostEqual(page['coverage']['image'], 16025 / 40000, delta=0.0001)
        self.assertEqual(page['coverage']['text'], 0)
        self.assertEqual(page['coverage']['overlap'], 0)

    def test_shifted_crop_nested_transform_and_overlap(self):
        # Two form transforms x -> .5*x + .1, followed by page scale 100
        # and translation (10,20), place the image at [25,35,50,60].
        content = 'q 100 0 0 100 10 20 cm /Fm Do Q'
        page = self.analyze(layout_pdf(content, crop=[30, 40, 130, 140], rotation=270, form_depth=2, form_matrix=b'/Matrix [.5 0 0 .5 .1 .1] '))['pages'][0]
        self.assert_box(page['page_box'], [30, 40, 130, 140])
        images = [r for r in page['regions'] if r['kind'] == 'image']
        self.assertEqual(len(images), 1)
        self.assert_box(images[0]['box'], [30, 40, 50, 60])
        self.assertAlmostEqual(page['coverage']['image'], .04, delta=.0001)
        self.assertEqual(page['coverage']['overlap'], 0)

        # L3 keeps tiny placements: x -> .001*x + 100 on the page, then .001*x in the form,
        # puts the unit image at [100,0,100.000001,100], a positive region and coverage.
        page = self.analyze(layout_pdf('q 0.001 0 0 100 100 0 cm /Fm Do Q', form_depth=1,
                                       form_content='q 0.001 0 0 1 0 0 cm /Im1 Do Q'))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['issues'], [])
        tiny, = [r for r in page['regions'] if r['kind'] == 'image']
        self.assert_box(tiny['box'], [100, 0, 100.000001, 100])
        self.assertGreater(tiny['box'][2], tiny['box'][0])
        self.assertGreater(page['coverage']['image'], 0)

    def test_native_text_inside_and_outside_image(self):
        image = 'q 160 0 0 100 0 0 cm /Im1 Do Q '
        # Helvetica H at 20pt has glyph box [1.54,0,12.92,14.36].
        # Scale and translate that known box to [20,y,120,y+20].
        for y, overlap in [(30, True), (170, False)]:
            with self.subTest(y=y):
                text = f'BT /F1 20 Tf 8.787346 0 0 1.392758 6.46749 {y} Tm (H) Tj ET'
                page = self.analyze(layout_pdf(image + text))['pages'][0]
                texts = [r for r in page['regions'] if r['kind'] == 'text']
                self.assertEqual(len(texts), 1)
                self.assertEqual(texts[0]['evidence']['source'], 'native_text')
                self.assert_box(texts[0]['box'], [20, y, 120, y + 20])
                expected = .05
                self.assertAlmostEqual(page['coverage']['image'], .4, delta=.0001)
                self.assertAlmostEqual(page['coverage']['text'], expected, delta=.0001)
                self.assertAlmostEqual(page['coverage']['overlap'], expected if overlap else 0, delta=.0001)

    def test_multiple_intervals_per_slab_overlap(self):
        # Images [0,0,100,100] and [0,120,100,160]; texts [20,90,60,130] and [40,150,80,170].
        # Within x=40..60 one text interval meets both images and one image meets both texts.
        # Image 10000+4000, text 1600+800, overlap 400+400+400; page area 40000.
        def text(x0, y0, x1, y1):  # Helvetica H at 20pt has glyph box [1.54,0,12.92,14.36]
            a, d = (x1 - x0) / 11.38, (y1 - y0) / 14.36
            return f'BT /F1 20 Tf {a:.6f} 0 0 {d:.6f} {x0 - 1.54 * a:.6f} {y0} Tm (H) Tj ET '
        content = ('q 100 0 0 100 0 0 cm /Im1 Do Q q 100 0 0 40 0 120 cm /Im1 Do Q '
                   + text(20, 90, 60, 130) + text(40, 150, 80, 170))
        page = self.analyze(layout_pdf(content))['pages'][0]
        texts = [r['box'] for r in page['regions'] if r['kind'] == 'text']
        self.assertEqual(len(texts), 2)
        self.assert_box(texts[0], [40, 150, 80, 170])
        self.assert_box(texts[1], [20, 90, 60, 130])
        self.assertAlmostEqual(page['coverage']['image'], 14000 / 40000, delta=.0001)
        self.assertAlmostEqual(page['coverage']['text'], 2400 / 40000, delta=.0001)
        self.assertAlmostEqual(page['coverage']['overlap'], 1200 / 40000, delta=.0001)

    def test_mixed_regions_connected_rules_and_sort_order(self):
        # Four horizontal and two vertical segments meet at endpoints. A repeated
        # placement produces another hint; the widget overlaps the image.
        grid = '0 w ' + ' '.join(f'20 {y} m 100 {y} l S' for y in (20, 40, 60, 80))
        grid += ' 20 20 m 20 80 l S 100 20 m 100 80 l S 20 20 m 100 20 l S'
        content = 'BT /F1 12 Tf 20 170 Td (Header) Tj ET q 120 0 0 100 10 10 cm /Im1 Do Q ' + grid
        page = self.analyze(layout_pdf(content, widget=True))['pages'][0]
        kinds = [r['kind'] for r in page['regions']]
        for kind in ('text', 'image', 'widget'):
            self.assertIn(kind, kinds)
        self.assertNotIn('table_candidate', kinds)
        self.assertEqual(page['rule_hints'], [
            {'axis': 'horizontal', 'position': y, 'start': 20, 'end': 100}
            for y in (20, 20, 40, 60, 80)
        ] + [
            {'axis': 'vertical', 'position': x, 'start': 20, 'end': 80}
            for x in (20, 100)
        ])
        keys = [(-r['box'][3], r['box'][0], -r['box'][1], r['box'][2], r['kind']) for r in page['regions']]
        self.assertEqual(keys, sorted(keys))

        # The same zero-width grid drawn in a form placed at 3x: hairlines stay
        # rules, so horizontals at form y=10..40 from x=10..50 give [30,30,150,120].
        form_grid = '0 w ' + ' '.join(f'10 {y} m 50 {y} l S' for y in (10, 20, 30, 40)) + ' 10 10 m 10 40 l S 50 10 m 50 40 l S'
        page = self.analyze(layout_pdf('q 3 0 0 3 0 0 cm /Fm Do Q', form_depth=1, form_content=form_grid))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        expected_scaled = ([{'axis': 'horizontal', 'position': y, 'start': 30, 'end': 150}
                            for y in (30, 60, 90, 120)]
                           + [{'axis': 'vertical', 'position': x, 'start': 30, 'end': 120}
                              for x in (30, 150)])
        self.assertEqual(page['rule_hints'], expected_scaled)

        # The top rule encoded as a cubic with collinear control points is the same straight hairline.
        cubic = form_grid.replace('10 40 m 50 40 l S', '10 40 m 20 40 40 40 50 40 c S')
        page = self.analyze(layout_pdf('q 3 0 0 3 0 0 cm /Fm Do Q', form_depth=1, form_content=cubic))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['rule_hints'], expected_scaled)

        # Horizontals under x -> .75*x + 10 meet the untransformed verticals.
        mixed = ('0 w q 0.75 0 0 1 10 0 cm ' + ' '.join(f'0 {y} m 100 {y} l S' for y in (10, 20, 30, 40))
                 + ' Q 10 10 m 10 40 l S 85 10 m 85 40 l S')
        page = self.analyze(layout_pdf(mixed))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['rule_hints'],
                         [{'axis': 'horizontal', 'position': y, 'start': 10, 'end': 85}
                          for y in (10, 20, 30, 40)]
                         + [{'axis': 'vertical', 'position': x, 'start': 10, 'end': 40}
                            for x in (10, 85)])

        # Fractional placement and endpoints are reported in page coordinates.
        fractional = form_grid.replace('50 ', '63.75 ')
        page = self.analyze(layout_pdf('q 1 0 0 1 .25 .5 cm /Fm Do Q', form_depth=1, form_content=fractional))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['rule_hints'],
                         [{'axis': 'horizontal', 'position': y, 'start': 10.25, 'end': 64}
                          for y in (10.5, 20.5, 30.5, 40.5)]
                         + [{'axis': 'vertical', 'position': x, 'start': 10.5, 'end': 40.5}
                            for x in (10.25, 64)])

        # Horizontals under x -> .8*x - 12.2 span 0.6..20.6 and touch verticals at 1 and 20.6: [0.6,10,20.6,40].
        # Moving the right vertical to 20.7 separates it but must not remove its hint.
        def translated(right):
            return ('0 w q 0.8 0 0 1 -12.2 0 cm ' + ' '.join(f'16 {y} m 41 {y} l S' for y in (10, 20, 30, 40))
                    + f' Q 1 10 m 1 40 l S {right} 10 m {right} 40 l S')
        page = self.analyze(layout_pdf(translated('20.6')))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(len(page['rule_hints']), 6)
        page = self.analyze(layout_pdf(translated('20.7')))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(len(page['rule_hints']), 6)

        # Translation can put the measured horizontal length either side of the threshold.
        threshold = ('0 w q 1 0 0 1 0.3 0 cm ' + ' '.join(f'0 {y} m 16 {y} l S' for y in (10, 20, 30, 40))
                     + ' Q 0.3 10 m 0.3 40 l S 16.3 10 m 16.3 40 l S')
        page = self.analyze(layout_pdf(threshold))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        # The PDFium-observed float bounds, not source decimals, decide inclusion.
        self.assertEqual([h['axis'] for h in page['rule_hints']].count('vertical'), 2)

    def test_clipped_rules(self):
        # Crop to [20,20,180,180]; rule centres outside it are excluded.
        content = ('0 w 0 30 m 200 30 l S 10 60 m 190 60 l S '
                   '0 90 m 200 90 l S 10 120 m 190 120 l S '
                   '40 0 m 40 200 l S 160 10 m 160 190 l S '
                   '0 10 m 200 10 l S 190 0 m 190 200 l S')
        page = self.analyze(layout_pdf(content, crop=[20, 20, 180, 180]))['pages'][0]
        self.assertEqual(page['rule_hints'],
                         [{'axis': 'horizontal', 'position': y, 'start': 20, 'end': 180}
                          for y in (30, 60, 90, 120)]
                         + [{'axis': 'vertical', 'position': x, 'start': 20, 'end': 180}
                            for x in (40, 160)])

    def test_measured_rule_thresholds(self):
        # 200-point page thresholds: horizontal 16, vertical 6. The endpoints
        # below are exactly representable IEEE binary32 measurements.
        content = ('0 w 0 20 m 15.999998092651367 20 l S '
                   '0 30 m 16 30 l S 0 40 m 16.000001907348633 40 l S '
                   '50 0 m 50 5.999999523162842 l S '
                   '60 0 m 60 6 l S 70 0 m 70 6.000000476837158 l S')
        page = self.analyze(layout_pdf(content))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['issues'], [])
        self.assertEqual(page['rule_hints'], [
            {'axis': 'horizontal', 'position': 30, 'start': 0, 'end': 16},
            {'axis': 'horizontal', 'position': 40, 'start': 0, 'end': 16.000001907348633},
            {'axis': 'vertical', 'position': 60, 'start': 0, 'end': 6},
            {'axis': 'vertical', 'position': 70, 'start': 0, 'end': 6.000000476837158},
        ])

    def test_disconnected_rules_and_empty_page_are_not_tables(self):
        # Each isolated group has two horizontals and two verticals, not four.
        content = ('0 w 10 20 m 70 20 l S 10 40 m 70 40 l S 10 20 m 10 40 l S 70 20 m 70 40 l S '
                   '110 120 m 180 120 l S 110 140 m 180 140 l S 110 120 m 110 140 l S 180 120 m 180 140 l S')
        page = self.analyze(layout_pdf(content))['pages'][0]
        self.assertEqual(page['rule_hints'],
                         [{'axis': 'horizontal', 'position': y, 'start': start, 'end': end}
                          for y, start, end in ((20, 10, 70), (40, 10, 70), (120, 110, 180), (140, 110, 180))]
                         + [{'axis': 'vertical', 'position': x, 'start': start, 'end': end}
                            for x, start, end in ((10, 20, 40), (70, 20, 40), (110, 120, 140), (180, 120, 140))])
        empty = self.analyze(layout_pdf(''))['pages'][0]
        self.assertEqual(empty['rule_hints'], [])
        self.assertEqual(empty['status'], 'analyzed')
        self.assertEqual(empty['regions'], [])
        self.assertEqual(empty['coverage'], {'image': 0, 'text': 0, 'overlap': 0})

    def test_borderless_table_has_text_but_no_ruled_candidate(self):
        content = ' '.join(
            f'BT /F1 12 Tf {x} {y} Td ({value}) Tj ET'
            for y, row in ((150, ('Item', 'Count')), (130, ('Bolt', '12')), (110, ('Nut', '8')))
            for x, value in zip((20, 110), row, strict=True)
        )
        page = self.analyze(layout_pdf(content))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertTrue(any(r['kind'] == 'text' for r in page['regions']))
        self.assertGreater(page['coverage']['text'], 0)
        self.assertEqual(page['rule_hints'], [])

    def test_failed_rule_and_widget_measurements_keep_other_evidence(self):
        grid = '0 w ' + ' '.join(f'20 {y} m 100 {y} l S' for y in (20, 40, 60, 80))
        grid += ' 20 20 m 20 80 l S 100 20 m 100 80 l S'
        content = 'q 100 0 0 100 20 20 cm /Im1 Do Q BT /F1 12 Tf 20 170 Td (Header) Tj ET ' + grid
        self.path.write_bytes(layout_pdf(content, widget=True))
        raw = pypdfium2.raw
        original_bounds = raw.FPDFPageObj_GetBounds
        original_rect = raw.FPDFAnnot_GetRect

        failed = False

        def fail_path_bounds(obj, *args):
            nonlocal failed
            if raw.FPDFPageObj_GetType(obj) == raw.FPDF_PAGEOBJ_PATH and not failed:
                failed = True
                return 0
            return original_bounds(obj, *args)

        complete = self.path.read_bytes()
        missing_rect = layout_pdf(content, widget=True, widget_rect=b'')  # PDFium reports a default empty Rect
        null_rect = layout_pdf(content, widget=True, widget_rect=b'/Rect null ')  # null equals an absent entry
        for name, failure, issue, retained_kind, data in (
            ('FPDFPageObj_GetBounds', fail_path_bounds, 'rules_incomplete', 'widget', complete),
            ('FPDFAnnot_GetRect', lambda *args: 0, 'widgets_incomplete', None, complete),
            ('FPDFAnnot_GetRect', original_rect, 'widgets_incomplete', None, missing_rect),
            ('FPDFAnnot_GetRect', original_rect, 'widgets_incomplete', None, null_rect),
        ):
            self.path.write_bytes(data)
            with self.subTest(issue=issue, data=len(data)), mock.patch.object(raw, name, failure):
                report = analyze_pdf(self.path)
            page = report['pages'][0]
            self.assertEqual(report['status'], 'partial')
            self.assertIn('layout_incomplete', report['issues'])
            self.assertEqual(page['status'], 'partial')
            self.assertIn(issue, page['issues'])
            kinds = [r['kind'] for r in page['regions']]
            for kind in ('text', 'image'):
                self.assertIn(kind, kinds)
            if retained_kind:
                self.assertIn(retained_kind, kinds)
            expected_hints = ([{'axis': 'horizontal', 'position': y, 'start': 20, 'end': 100}
                               for y in (20, 40, 60, 80)]
                              + [{'axis': 'vertical', 'position': x, 'start': 20, 'end': 80}
                                 for x in (20, 100)])
            self.assertAlmostEqual(page['coverage']['image'], .25, delta=.0001)
            self.assertGreater(page['coverage']['text'], 0)
            self.assertEqual(page['coverage']['overlap'], 0)
            self.assertEqual(page['rule_hints'], expected_hints[1:] if issue == 'rules_incomplete' else expected_hints)

        # A supplied zero-area Rect is a measured empty widget box, not a fault.
        page = self.analyze(layout_pdf(content, widget=True, widget_rect=b'/Rect [20 20 20 40] '))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assertEqual(page['issues'], [])
        self.assertNotIn('widget', [r['kind'] for r in page['regions']])

    def test_truncated_forms_keep_sibling_in_both_orders(self):
        sibling = 'q 40 0 0 50 120 100 cm /Im1 Do Q'
        nested = 'q 10 0 0 10 10 10 cm /Fm Do Q'
        for content in (sibling + ' ' + nested, nested + ' ' + sibling):
            with self.subTest(content=content):
                report = self.analyze(layout_pdf(content, form_depth=17))
                page = report['pages'][0]
                self.assertEqual(report['status'], 'partial')
                self.assertIn('layout_incomplete', report['issues'])
                self.assertEqual(page['status'], 'partial')
                self.assertIn('image_incomplete', page['issues'])
                self.assertIsNone(page['coverage']['image'])
                self.assertIsNone(page['coverage']['overlap'])
                self.assertEqual(page['coverage']['text'], 0)
                self.assertTrue(any(r['kind'] == 'image' and all(abs(a-b) < .001 for a, b in zip(r['box'], [120, 100, 160, 150], strict=True)) for r in page['regions']))

    def test_failed_geometry_does_not_invent_coordinates(self):
        self.path.write_bytes(layout_pdf('q 100 0 0 100 20 20 cm /Im1 Do Q'))
        with mock.patch.object(pypdfium2.PdfPage, 'get_bbox', side_effect=RuntimeError('geometry unavailable')):
            report = analyze_pdf(self.path)
        page = report['pages'][0]
        self.assertEqual(page['status'], 'partial')
        self.assertIn('geometry_unavailable', page['issues'])
        self.assertIsNone(page['page_box'])
        self.assertEqual(page['regions'], [])
        self.assertEqual(page['coverage'], {'image': None, 'text': None, 'overlap': None})
        self.assertEqual(page['rule_hints'], [])

        # PDFium silently replaces an empty crop with the media box and an empty
        # media box with Letter; explicit local degenerate boxes are not safe geometry.
        image = 'q 100 0 0 100 20 20 cm /Im1 Do Q'
        empty_media = layout_pdf(image).replace(b'/MediaBox [0 0 200 200]', b'/MediaBox [0 0 200   0]')
        for data in (layout_pdf(image, crop=[20, 0, 20, 200]), empty_media):
            with self.subTest(data=data[-80:]):
                report = self.analyze(data)
                page = report['pages'][0]
                self.assertEqual(report['status'], 'partial')
                self.assertEqual(page['status'], 'partial')
                self.assertEqual(page['issues'], ['geometry_unavailable'])
                self.assertIsNone(page['page_box'])
                self.assertEqual(page['regions'], [])
                self.assertEqual(page['coverage'], {'image': None, 'text': None, 'overlap': None})
        page = self.analyze(layout_pdf(image, inherit_media=True))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assert_box(page['page_box'], [0, 0, 200, 200])
        self.assertAlmostEqual(page['coverage']['image'], .25, delta=.0001)
        # R2: inherited boxes report PDFium's effective geometry. A degenerate inherited media box
        # yields the same Letter page as a valid inherited Letter box; a degenerate inherited crop
        # yields the inherited media box, as with no crop. Neither is an inferred error.
        letter = layout_pdf(image, inherit_media=True).replace(b'/MediaBox [0 0 200 200]', b'/MediaBox [0 0 612 792]')
        inherited_empty_media = layout_pdf(image, inherit_media=True).replace(b'/MediaBox [0 0 200 200]', b'/MediaBox [0 0 200   0]')
        inherited_empty_crop = layout_pdf(image, crop=[20, 0, 20, 200], inherit_media=True, inherit_crop=True)
        for data, page_box, image_fraction in ((letter, [0, 0, 612, 792], 10000 / (612 * 792)),
                                               (inherited_empty_media, [0, 0, 612, 792], 10000 / (612 * 792)),
                                               (inherited_empty_crop, [0, 0, 200, 200], .25)):
            with self.subTest(data=data[-80:]):
                report = self.analyze(data)
                page = report['pages'][0]
                self.assertEqual(report['status'], 'ok')
                self.assertEqual(page['status'], 'analyzed')
                self.assertEqual(page['issues'], [])
                self.assert_box(page['page_box'], page_box)
                self.assertEqual(page['coverage']['text'], 0)
                self.assertEqual(page['coverage']['overlap'], 0)
                self.assertAlmostEqual(page['coverage']['image'], image_fraction, delta=.0001)
        # A valid inherited crop with a nonzero origin is still the effective geometry.
        page = self.analyze(layout_pdf(image, crop=[20, 20, 120, 120], inherit_media=True, inherit_crop=True))['pages'][0]
        self.assertEqual(page['status'], 'analyzed')
        self.assert_box(page['page_box'], [20, 20, 120, 120])
        self.assertAlmostEqual(page['coverage']['image'], 1, delta=.0001)

    def test_failed_text_measurement_keeps_image_and_unknown_coverage(self):
        self.path.write_bytes(layout_pdf('q 100 0 0 100 20 20 cm /Im1 Do Q BT /F1 20 Tf 20 30 Td (H) Tj ET'))
        with mock.patch.object(pypdfium2.PdfPage, 'get_textpage', side_effect=RuntimeError('text unavailable')):
            report = analyze_pdf(self.path)
        page = report['pages'][0]
        self.assertEqual(page['status'], 'partial')
        self.assertIn('text_incomplete', page['issues'])
        self.assertIn('layout_incomplete', report['issues'])
        self.assertIsNone(page['coverage']['text'])
        self.assertIsNone(page['coverage']['overlap'])
        self.assertAlmostEqual(page['coverage']['image'], .25, delta=.0001)
        self.assertTrue(any(r['kind'] == 'image' for r in page['regions']))

    def test_failed_middle_page_preserves_physical_slots(self):
        self.path.write_bytes(make_pdf(['', '', 'q 100 0 0 100 20 20 cm /Im1 Do Q']))
        original = pypdfium2.PdfDocument.get_page

        def fail_middle(document, index, *args, **kwargs):
            if index == 1:
                raise RuntimeError('unavailable page')
            return original(document, index, *args, **kwargs)

        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', fail_middle):
            report = analyze_pdf(self.path)
        self.assertEqual(report['status'], 'partial')
        self.assertIn('layout_incomplete', report['issues'])
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2, 3])
        middle = report['pages'][1]
        self.assertEqual(middle['status'], 'failed')
        self.assertIsNone(middle['page_box'])
        self.assertEqual(middle['regions'], [])
        self.assertEqual(middle['coverage'], {'image': None, 'text': None, 'overlap': None})
        self.assertEqual(middle['rule_hints'], [])
        self.assertEqual(report['pages'][2]['status'], 'analyzed')
        self.assertAlmostEqual(report['pages'][2]['coverage']['image'], .25, delta=.0001)
