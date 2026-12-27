"""Internal navigation for FrameLog's own Qt 6.8 A4 PDFs.

QPdfWriter has no public PDF link or outline API. Expect precisely the classic
xref, flat page tree, empty annotation arrays and 144 dpi used by Report. No
PDFs from disk are accepted. Never search image, font or text streams for PDF
syntax. Rewrite only the catalog and empty arrays, then emit one xref table.
"""
from io import BytesIO
import re


def _check(condition, where):
    if not condition:
        raise OSError(f'PDF 导航生成失败（{where}），请检查报告与 Qt 版本')


def _structure(data, count):
    _check(data.startswith(b'%PDF-1.4\n'), '格式')
    end = re.search(rb'startxref\n(\d{1,10}) *\n%%EOF\n\Z', data[-64:])
    _check(end, '文件结尾')
    xref = int(end[1])
    head = re.match(rb'xref\n0 (\d{1,10})\n0000000000 65535 f \n', data[xref:xref+48])
    _check(head, '交叉引用表')
    size = int(head[1])
    cursor = xref + head.end()
    tail = cursor + 20 * (size-1)
    trailer = re.fullmatch(
        rb'trailer\n<<\n/Size (\d+) *\n(/Info 1 0 R\n/Root 3 0 R\n'
        rb'/ID \[ <[0-9a-fA-F]+> <[0-9a-fA-F]+> \]\n>>\nstartxref\n)\d+ *\n%%EOF\n',
        data[tail:])
    _check(5 < size and trailer and int(trailer[1]) == size, '尾部字典')

    offsets = {}
    for n in range(1, size):
        row = data[cursor:cursor+20]
        _check(re.fullmatch(rb'\d{10} 00000 n \n', row), '对象索引')
        offset = int(row[:10])
        _check(offset < xref and data.startswith(b'%d 0 obj\n' % n, offset), '对象偏移量')
        offsets[n] = offset
        cursor += 20
    order = sorted(offsets, key=offsets.get)
    ends = dict(zip(order, [offsets[n] for n in order[1:]] + [xref]))

    def body(n):
        _check(n in offsets, '对象编号')
        start, stop = offsets[n], ends[n]
        _check(data[stop-7:stop] == b'endobj\n', '对象结尾')
        return data[start+len(b'%d 0 obj\n' % n):stop-7]

    catalog = body(3)
    _check(catalog == b'<<\n/Type /Catalog\n/Pages 4 0 R\n/Names 5 0 R\n/Metadata 2 0 R\n>>\n',
           '目录结构')
    tree = re.fullmatch(rb'<<\n/Type /Pages\n/Kids \n\[\n((?:\d+ 0 R\n)+)\]\n/Count (\d+)\n'
                        rb'/ProcSet \[/PDF /Text /ImageB /ImageC\]\n>>\n', body(4))
    _check(tree and int(tree[2]) == count > 0, '页面总数')
    pages = [int(k) for k in re.findall(rb'(\d+) 0 R', tree[1])]
    _check(len(pages) == len(set(pages)) == count, '页面顺序')
    box = rb'\[0 0 595\.000000 842\.000000\]\n'
    arrays = {}
    for page in pages:
        spec = re.fullmatch(rb'<<\n/Type /Page\n/Parent 4 0 R\n/Contents (\d+) 0 R\n'
                            rb'/Resources (\d+) 0 R\n/Annots (\d+) 0 R\n/MediaBox ' + box +
                            rb'/TrimBox ' + box + rb'>>\n', body(page))
        _check(spec and int(spec[1]) in offsets and int(spec[2]) in offsets, '页面尺寸与引用')
        n = int(spec[3])
        _check(n not in arrays and body(n) == b'[ ]\n', '批注区')
        arrays[n] = []
    return offsets, ends, order, pages, arrays, catalog, trailer[2]


def navigate(data, count, anchors, bookmarks, links):
    offsets, ends, order, pages, arrays, catalog, tail = _structure(data, count)
    size = len(offsets)+1
    root = size
    last = root + len(bookmarks)
    _check(last > root, '书签数')
    objects = {
        3: catalog[:-3] + b'/PageMode /UseOutlines\n/Outlines %d 0 R\n>>\n' % root,
        root: b'<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>\n' %
              (root+1, last, len(bookmarks)),
    }

    def destination(key):
        page, top = anchors.get(key, (0, 0))
        _check(1 <= page <= count and 0 <= top < 1684, '跳转目标')
        return b'/Dest [%d 0 R /XYZ null %.1f null]' % (pages[page-1], 842-top/2)

    for n, (title, key) in enumerate(bookmarks, root+1):
        # Only hex digits enter the PDF string, including for customer titles.
        value = ('\ufeff' + title).encode('utf-16-be').hex().encode('ascii')
        item = b'<< /Title <%s> /Parent %d 0 R ' % (value, root)
        if n > root+1:
            item += b'/Prev %d 0 R ' % (n-1)
        if n < last:
            item += b'/Next %d 0 R ' % (n+1)
        objects[n] = item + destination(key) + b' >>\n'

    per_page = list(arrays.values())
    for n, (page, rect, key) in enumerate(links, last+1):
        left, top, right, bottom = rect
        _check(1 <= page <= count and 0 <= left < right <= 1190 and 0 <= top < bottom <= 1684,
               '点击范围')
        box = b'[%.1f %.1f %.1f %.1f]' % (left/2, 842-bottom/2, right/2, 842-top/2)
        objects[n] = (b'<< /Type /Annot /Subtype /Link /Border [0 0 0] /Rect ' + box +
                      b' ' + destination(key) + b' >>\n')
        per_page[page-1].append(b'%d 0 R' % n)
    for n, refs in arrays.items():
        _check(refs, '缺少目录链接')
        objects[n] = b'[ ' + b' '.join(refs) + b' ]\n'

    # Keep the original physical ordering. Copy opaque objects byte for byte.
    output = BytesIO()
    source = memoryview(data)
    output.write(source[:offsets[order[0]]])
    positions = [0] * (last+len(links)+1)
    for n in order + list(range(size, len(positions))):
        positions[n] = output.tell()
        if n in objects:
            output.write(b'%d 0 obj\n' % n + objects[n] + b'endobj\n')
        else:
            output.write(source[offsets[n]:ends[n]])
    start = output.tell()
    _check(start < 10**10, '文件大小')
    output.write(b'xref\n0 %d\n0000000000 65535 f \n' % len(positions))
    for pos in positions[1:]:
        output.write(b'%010d 00000 n \n' % pos)
    output.write(b'trailer\n<<\n/Size %d\n' % len(positions) + tail + b'%d\n%%%%EOF\n' % start)
    return output.getvalue()
