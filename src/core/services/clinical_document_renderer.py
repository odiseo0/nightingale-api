from __future__ import annotations

from dataclasses import dataclass

from src.core.constants import CLINICAL_DOCUMENT_TEMPLATE_VERSION


@dataclass(frozen=True, slots=True)
class DocumentTextBlock:
    """Titled or untitled section of wrapped lines in a clinical document PDF."""

    heading: str | None
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RenderedDocumentLayout:
    """Layout data rendered into a US Letter multi-page PDF 1.4 document."""

    title: str
    subtitle: str
    account_lines: tuple[str, ...]
    document_number: str
    issued_date_label: str
    copy_label: str
    metadata_lines: tuple[str, ...]
    blocks: tuple[DocumentTextBlock, ...]
    signature_lines: tuple[str, ...]
    qr_payload: str | None
    qr_caption: str
    signature_heading: str = ""
    no_qr_title: str = ""
    no_qr_subtitle: str = ""
    template_version: str = CLINICAL_DOCUMENT_TEMPLATE_VERSION
    watermark_text: str | None = None


# ISO/IEC 18004 Versions 1..10, Error Correction Level L:
# (version, total_data_cw, ec_cw_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw, remainder_bits, alignment_coords)
_QR_VERSION_SPECS: tuple[
    tuple[int, int, int, int, int, int, int, int, tuple[int, ...]], ...
] = (
    (1, 19, 7, 1, 19, 0, 0, 0, ()),
    (2, 34, 10, 1, 34, 0, 0, 7, (6, 18)),
    (3, 55, 15, 1, 55, 0, 0, 7, (6, 22)),
    (4, 80, 20, 1, 80, 0, 0, 7, (6, 26)),
    (5, 108, 26, 1, 108, 0, 0, 7, (6, 30)),
    (6, 136, 18, 2, 68, 0, 0, 7, (6, 34)),
    (7, 156, 20, 2, 78, 0, 0, 0, (6, 22, 38)),
    (8, 194, 24, 2, 97, 0, 0, 0, (6, 24, 42)),
    (9, 232, 30, 2, 116, 0, 0, 0, (6, 26, 46)),
    (10, 274, 18, 2, 68, 2, 69, 0, (6, 28, 50)),
)


def _gf_init() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    value = 1

    for index in range(255):
        exp[index] = value
        log[value] = index
        value <<= 1

        if value & 0x100:
            value ^= 0x11D

    for index in range(255, 512):
        exp[index] = exp[index - 255]

    return exp, log


_GF_EXP, _GF_LOG = _gf_init()


def _gf_mul(left: int, right: int) -> int:
    if left == 0 or right == 0:
        return 0
    return _GF_EXP[_GF_LOG[left] + _GF_LOG[right]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for index in range(degree):
        factor = [1, _GF_EXP[index]]
        next_poly = [0] * (len(poly) + 1)
        for i, coeff_a in enumerate(poly):
            for j, coeff_b in enumerate(factor):
                next_poly[i + j] ^= _gf_mul(coeff_a, coeff_b)
        poly = next_poly
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator(ec_count)
    reg = [*data, *([0] * ec_count)]
    for i in range(len(data)):
        coef = reg[i]
        if coef != 0:
            for j in range(1, len(gen)):
                reg[i + j] ^= _gf_mul(gen[j], coef)
    return reg[len(data) :]


def _format_bits_ecc_l_mask0() -> int:
    # ECC Level L = 0b01, Mask 0 = 0b000 -> data = 0b01000 (8)
    data = 0b01000
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for shift in range(5, -1, -1):
        if rem & (1 << (shift + 12)):
            rem ^= 0x1F25 << shift
    return (version << 12) | rem


def encode_qr_matrix(data: str) -> list[list[bool]]:
    """Encode UTF-8 text into a deterministic ISO/IEC 18004 Byte-mode QR matrix (ECC-L)."""

    raw = data.encode("utf-8")
    if not raw:
        raise ValueError("El contenido del QR no puede estar vacío")

    chosen = None
    for spec in _QR_VERSION_SPECS:
        version, total_data_cw = spec[0], spec[1]
        count_bits = 8 if version < 10 else 16
        capacity_bits = total_data_cw * 8
        needed_bits = 4 + count_bits + len(raw) * 8
        if needed_bits <= capacity_bits:
            chosen = spec
            break
    if chosen is None:
        raise ValueError("El contenido del QR excede la capacidad máxima (Versión 10)")

    (
        version,
        total_data_cw,
        ec_cw_per_block,
        g1_blocks,
        g1_data_cw,
        g2_blocks,
        g2_data_cw,
        remainder_bits,
        align_coords,
    ) = chosen

    bits: list[int] = []

    def push_bits(value: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((value >> shift) & 1)

    push_bits(0b0100, 4)  # Byte mode
    push_bits(len(raw), 8 if version < 10 else 16)
    for byte in raw:
        push_bits(byte, 8)

    capacity_bits = total_data_cw * 8
    terminator = min(4, capacity_bits - len(bits))
    push_bits(0, terminator)
    while len(bits) % 8 != 0:
        bits.append(0)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(bits) < capacity_bits:
        push_bits(pad_bytes[pad_idx % 2], 8)
        pad_idx += 1

    data_codewords = [
        sum(bits[i + b] << (7 - b) for b in range(8)) for i in range(0, len(bits), 8)
    ]

    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0

    for count, block_len in ((g1_blocks, g1_data_cw), (g2_blocks, g2_data_cw)):
        for _ in range(count):
            block = data_codewords[offset : offset + block_len]
            offset += block_len
            data_blocks.append(block)
            ec_blocks.append(_rs_remainder(block, ec_cw_per_block))

    stream_bits: list[int] = []
    max_data_len = max(len(block) for block in data_blocks)

    for idx in range(max_data_len):
        for block in data_blocks:
            if idx < len(block):
                for shift in range(7, -1, -1):
                    stream_bits.append((block[idx] >> shift) & 1)

    for idx in range(ec_cw_per_block):
        for block in ec_blocks:
            for shift in range(7, -1, -1):
                stream_bits.append((block[idx] >> shift) & 1)

    stream_bits.extend([0] * remainder_bits)

    size = 17 + 4 * version
    modules: list[list[bool]] = [[False] * size for _ in range(size)]
    reserved: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_module(row: int, col: int, dark: bool) -> None:
        modules[row][col] = dark
        reserved[row][col] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r = top + dr
                c = left + dc

                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_module(r, c, in_outer and (on_border or in_center))

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for ar in align_coords:
        for ac in align_coords:
            if reserved[ar][ac]:
                continue

            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_module(ar + dr, ac + dc, dark)

    for pos in range(8, size - 8):
        dark = pos % 2 == 0

        if not reserved[6][pos]:
            set_module(6, pos, dark)

        if not reserved[pos][6]:
            set_module(pos, 6, dark)

    set_module(4 * version + 9, 8, True)

    # Reserve format info areas before data placement
    for idx in range(9):
        if idx != 6:
            reserved[8][idx] = True
            reserved[idx][8] = True

    for idx in range(8):
        reserved[8][size - 1 - idx] = True
        reserved[size - 1 - idx][8] = True

    if version >= 7:
        v_bits = _version_bits(version)

        for i in range(18):
            bit = bool((v_bits >> i) & 1)
            r = i // 3
            c = size - 11 + (i % 3)
            set_module(r, c, bit)
            set_module(c, r, bit)

    bit_index = 0
    col = size - 1
    going_up = True

    while col > 0:
        if col == 6:
            col -= 1

        rows = range(size - 1, -1, -1) if going_up else range(size)

        for row in rows:
            for delta in (0, -1):
                c = col + delta

                if not reserved[row][c]:
                    bit = (
                        bool(stream_bits[bit_index])
                        if bit_index < len(stream_bits)
                        else False
                    )
                    bit_index += 1

                    if (row + c) % 2 == 0:
                        bit = not bit

                    modules[row][c] = bit

        col -= 2
        going_up = not going_up

    fmt = _format_bits_ecc_l_mask0()

    for i in range(15):
        bit = bool((fmt >> i) & 1)

        # First copy
        if i < 6:
            modules[8][i] = bit
        elif i < 8:
            modules[8][i + 1] = bit
        elif i == 8:
            modules[7][8] = bit
        else:
            modules[14 - i][8] = bit

        # Second copy
        if i < 8:
            modules[size - 1 - i][8] = bit
        else:
            modules[8][size - 15 + i] = bit

    return modules


_UNICODE_FALLBACKS: tuple[tuple[str, str], ...] = (
    ("≥", ">="),
    ("≤", "<="),
    ("→", "->"),
    ("←", "<-"),
    ("↔", "<->"),
    ("≠", "!="),
    ("−", "-"),
    ("\u2011", "-"),
    ("\u00a0", " "),
    ("•", "-"),
)


def _pdf_escape(text: str) -> str:
    normalized = text

    for src, dst in _UNICODE_FALLBACKS:
        if src in normalized:
            normalized = normalized.replace(src, dst)

    raw = normalized.encode("cp1252", errors="replace")
    parts: list[str] = []

    for byte in raw:
        if byte == 0x5C:  # backslash
            parts.append(r"\\")
        elif byte == 0x28:  # (
            parts.append(r"\(")
        elif byte == 0x29:  # )
            parts.append(r"\)")
        elif 0x20 <= byte <= 0x7E:
            parts.append(chr(byte))
        else:
            parts.append(f"\\{byte:03o}")

    return "".join(parts)


def _wrap_text(text: str, max_chars: int) -> list[str]:
    if not text:
        return [""]
    wrapped: list[str] = []
    for paragraph in text.splitlines() or [""]:
        stripped = paragraph.strip()
        if not stripped:
            wrapped.append("")
            continue
        words = stripped.split()
        current = ""
        for word in words:
            if len(word) > max_chars:
                if current:
                    wrapped.append(current)
                    current = ""
                for start in range(0, len(word), max_chars):
                    chunk = word[start : start + max_chars]
                    if len(chunk) == max_chars:
                        wrapped.append(chunk)
                    else:
                        current = chunk
                continue
            candidate = word if not current else f"{current} {word}"
            if len(candidate) <= max_chars:
                current = candidate
            else:
                wrapped.append(current)
                current = word
        if current:
            wrapped.append(current)
    return wrapped or [""]


@dataclass(frozen=True, slots=True)
class _BodyLine:
    text: str
    bold: bool = False


def _build_body_blocks(layout: RenderedDocumentLayout) -> list[list[_BodyLine]]:
    blocks: list[list[_BodyLine]] = []
    total_blocks = len(layout.blocks)
    for idx, block in enumerate(layout.blocks):
        items: list[_BodyLine] = []
        if block.heading:
            for sub in _wrap_text(block.heading, 82):
                items.append(_BodyLine(text=sub, bold=True))
        for line in block.lines:
            for sub in _wrap_text(line, 92):
                items.append(_BodyLine(text=sub, bold=False))
        if idx < total_blocks - 1:
            items.append(_BodyLine(text="", bold=False))
        blocks.append(items)
    return blocks


def _paginate_body(
    blocks: list[list[_BodyLine]],
    first_page_capacity: int,
    next_page_capacity: int,
) -> list[list[_BodyLine]]:
    if not blocks:
        return [[]]
    pages: list[list[_BodyLine]] = []
    current: list[_BodyLine] = []
    capacity = first_page_capacity
    for block in blocks:
        # Keep short blocks atomic; for long narrative blocks, only break if < 3 lines fit.
        if (
            current
            and len(current) + len(block) > capacity
            and (
                (len(block) <= 8 and len(block) <= next_page_capacity)
                or (capacity - len(current) < min(3, len(block)))
            )
        ):
            pages.append(current)
            current = []
            capacity = next_page_capacity
        for line in block:
            if not current and not line.text:
                continue
            if len(current) >= capacity:
                pages.append(current)
                current = []
                capacity = next_page_capacity
                if not line.text:
                    continue
            current.append(line)
    if any(item.text for item in current) or not pages:
        pages.append(current)
    return pages


def render_clinical_document_pdf(layout: RenderedDocumentLayout) -> bytes:
    """Render a US Letter (612x792 pt) multi-page PDF 1.4 clinical document with vector QR."""

    page_width = 612.0
    page_height = 792.0
    margin = 48.0
    content_width = page_width - 2 * margin
    footer_top = 152.0
    line_height = 13.0

    # Compute top height consumed by header + optional banner + metadata on page 1 vs page >= 2
    # Wrap account header lines so long practice names/addresses never collide with right_x.
    wrapped_account_lines: list[str] = [
        sub for acc_line in layout.account_lines for sub in _wrap_text(acc_line, 52)
    ]
    header_lines_count = max(len(wrapped_account_lines), 1)
    wrapped_watermark_lines: list[str] = (
        _wrap_text(layout.watermark_text, 82) if layout.watermark_text else []
    )
    watermark_drop = (
        22.0 + (len(wrapped_watermark_lines) - 1) * 11.0
        if wrapped_watermark_lines
        else 0.0
    )
    page1_meta_lines: list[str] = []
    for meta in layout.metadata_lines:
        page1_meta_lines.extend(_wrap_text(meta, 92))
    header_bottom_y = (page_height - margin) - 27.0 - header_lines_count * 12.0
    after_banner_y = header_bottom_y - watermark_drop
    page1_body_start_y = (
        after_banner_y - 14.0 - len(page1_meta_lines) * 12.0 - 4.0 - 14.0
    )
    next_body_start_y = after_banner_y - 14.0 - 14.0 - 4.0 - 14.0
    first_capacity = max(
        1, int((page1_body_start_y - (footer_top + 10.0)) // line_height) + 1
    )
    next_capacity = max(
        1, int((next_body_start_y - (footer_top + 10.0)) // line_height) + 1
    )

    body_blocks = _build_body_blocks(layout)
    pages_body = _paginate_body(body_blocks, first_capacity, next_capacity)
    total_pages = len(pages_body)

    qr_matrix = encode_qr_matrix(layout.qr_payload) if layout.qr_payload else None

    streams: list[bytes] = []
    for page_index, page_lines in enumerate(pages_body, start=1):
        cmds: list[str] = []

        def draw_text(
            x: float,
            y: float,
            text: str,
            *,
            bold: bool = False,
            size: int = 10,
            _cmds: list[str] = cmds,
        ) -> None:
            font = "/F2" if bold else "/F1"
            _cmds.append(
                f"BT {font} {size} Tf {x:.2f} {y:.2f} Td ({_pdf_escape(text)}) Tj ET"
            )

        # Header left: account info
        y = page_height - margin
        draw_text(margin, y, layout.title, bold=True, size=13)
        right_x = page_width - margin - 185.0
        draw_text(right_x, y, f"Nro: {layout.document_number}", bold=True, size=10)

        y -= 14.0
        draw_text(margin, y, layout.copy_label, bold=True, size=10)
        draw_text(right_x, y, f"Fecha: {layout.issued_date_label}", bold=False, size=9)

        y -= 13.0
        draw_text(
            right_x,
            y,
            f"Página {page_index} de {total_pages} · {layout.template_version}",
            bold=False,
            size=8,
        )
        for acc_line in wrapped_account_lines:
            draw_text(margin, y, acc_line, bold=False, size=9)
            y -= 12.0

        y = min(y, page_height - margin - 27.0 - 12.0)
        cmds.append(
            f"0.6 w {margin:.2f} {y:.2f} m {page_width - margin:.2f} {y:.2f} l S"
        )

        if wrapped_watermark_lines:
            y -= 16.0
            box_height = 16.0 + (len(wrapped_watermark_lines) - 1) * 11.0
            box_y = y - (len(wrapped_watermark_lines) - 1) * 11.0 - 4.0
            cmds.append(
                f"0.92 g {margin:.2f} {box_y:.2f} {content_width:.2f} {box_height:.2f} re f 0 g"
            )
            for wm_idx, wm_line in enumerate(wrapped_watermark_lines):
                if wm_idx > 0:
                    y -= 11.0
                draw_text(margin + 6.0, y, wm_line, bold=True, size=9)
            y -= 6.0

        y -= 14.0
        if page_index == 1:
            for meta in page1_meta_lines:
                draw_text(margin, y, meta, bold=False, size=9)
                y -= 12.0
        else:
            draw_text(
                margin,
                y,
                f"Continuación · {layout.subtitle} · {layout.document_number}",
                bold=True,
                size=9,
            )
            y -= 14.0

        y -= 4.0
        cmds.append(
            f"0.4 w {margin:.2f} {y:.2f} m {page_width - margin:.2f} {y:.2f} l S"
        )
        y -= 14.0

        for item in page_lines:
            if item.text:
                draw_text(
                    margin,
                    y,
                    item.text,
                    bold=item.bold,
                    size=9 if not item.bold else 10,
                )
            y -= line_height

        # Footer divider
        cmds.append(
            f"0.5 w {margin:.2f} {footer_top:.2f} m {page_width - margin:.2f} {footer_top:.2f} l S"
        )

        # Left footer: blank handwritten signature & stamp box
        sig_w = 340.0
        sig_h = 88.0
        sig_y = margin
        cmds.append(f"0.6 w {margin:.2f} {sig_y:.2f} {sig_w:.2f} {sig_h:.2f} re S")
        if layout.signature_heading:
            draw_text(
                margin + 8.0,
                sig_y + sig_h - 14.0,
                layout.signature_heading,
                bold=True,
                size=8,
            )
        wrapped_sig_lines = [
            wrapped
            for sig_line in layout.signature_lines
            for wrapped in _wrap_text(sig_line, 64)
            if wrapped
        ]
        sig_line_y = sig_y + 40.0
        cmds.append(
            f"0.5 w {margin + 12.0:.2f} {sig_line_y:.2f} m {margin + sig_w - 12.0:.2f} {sig_line_y:.2f} l S"
        )
        text_y = sig_line_y - 9.0
        for sig_line in wrapped_sig_lines[:4]:
            draw_text(margin + 12.0, text_y, sig_line, bold=False, size=8)
            text_y -= 8.5

        # Right footer: vector QR code or draft notice
        qr_box_x = page_width - margin - 148.0
        qr_box_y = margin
        qr_box_w = 148.0
        qr_box_h = 88.0
        cmds.append(
            f"0.6 w {qr_box_x:.2f} {qr_box_y:.2f} {qr_box_w:.2f} {qr_box_h:.2f} re S"
        )

        if qr_matrix is not None:
            matrix_size = len(qr_matrix)
            qr_draw_size = 64.0
            module_size = qr_draw_size / matrix_size
            qr_origin_x = qr_box_x + (qr_box_w - qr_draw_size) / 2.0
            qr_origin_y = qr_box_y + 18.0
            cmds.append("0 g")

            for r_idx, row in enumerate(qr_matrix):
                for c_idx, dark in enumerate(row):
                    if dark:
                        rx = qr_origin_x + c_idx * module_size
                        ry = qr_origin_y + (matrix_size - 1 - r_idx) * module_size
                        cmds.append(
                            f"{rx:.2f} {ry:.2f} {module_size:.2f} {module_size:.2f} re f"
                        )

            draw_text(
                qr_box_x + 8.0, qr_box_y + 7.0, layout.qr_caption, bold=False, size=7
            )
        else:
            if layout.no_qr_title:
                draw_text(
                    qr_box_x + 12.0,
                    qr_box_y + 48.0,
                    layout.no_qr_title,
                    bold=True,
                    size=9,
                )
            if layout.no_qr_subtitle:
                draw_text(
                    qr_box_x + 12.0,
                    qr_box_y + 34.0,
                    layout.no_qr_subtitle,
                    bold=False,
                    size=8,
                )

        streams.append("\n".join(cmds).encode("ascii"))

    # Assemble PDF 1.4 objects
    # Object 1: Catalog
    # Object 2: Pages
    # Object 3: Font F1 (/Helvetica WinAnsiEncoding)
    # Object 4: Font F2 (/Helvetica-Bold WinAnsiEncoding)
    # Objects 5..(4 + 2*N): (Page_i, Contents_i)
    objects: list[bytes] = []
    page_obj_ids: list[int] = []
    first_page_obj_id = 5

    for i in range(total_pages):
        page_obj_ids.append(first_page_obj_id + 2 * i)

    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        f"<< /Type /Pages /Kids [{kids_ref}] /Count {total_pages} >>".encode("ascii")
    )
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )

    for i, stream in enumerate(streams):
        page_id = first_page_obj_id + 2 * i
        content_id = page_id + 1
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        objects.append(
            b"<< /Length "
            + str(len(stream)).encode("ascii")
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []

    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"

    xref_offset = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    pdf += b"0000000000 65535 f \n"

    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode("ascii")

    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")

    return bytes(pdf)
