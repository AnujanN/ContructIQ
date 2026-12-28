"""Create a self-contained, read-only source check outside the repository index."""

import base64
import hashlib
from collections import defaultdict
from html import escape
from pathlib import Path

from app.reference_data import PARSER, Source

STYLE = """
*{box-sizing:border-box} body{margin:0;background:#f3f6f4;color:#21372f;
font:15px/1.5 system-ui,sans-serif}main{max-width:1600px;margin:auto;padding:3vw}
header,section{background:white;border:1px solid #dbe6df;border-radius:14px;
padding:24px;margin-bottom:18px}h1,h2,p{margin:0 0 12px}h1{font-size:28px}
h2{font-size:19px}small,code{display:block;color:#52675c;overflow-wrap:anywhere}
b{color:#156849}em{font-style:normal;color:#983823;font-weight:600}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;
padding:12px 9px;border-bottom:1px solid #dbe6df;vertical-align:top}
th{background:#e8f0eb}td{white-space:pre-wrap;overflow-wrap:anywhere}
.split{display:grid;gap:20px;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
img{width:100%;height:auto}.scroll{overflow:auto}tr.bad{background:#fff2eb}
@media(max-width:1050px){.split{display:block}}
"""


def render_row(row):
    raw = row["original"]
    location = f"Record {row['source_row']}"
    if "worksheet_row" in raw:
        location = f"{raw['sheet']} · row {raw['worksheet_row']}"
    elif "table_row" in raw:
        location = f"Table {raw['table']} · row {raw['table_row']}"
    result = (
        f"<em>{escape(row['reason'])}</em>"
        if "reason" in row
        else f"<b>LKR {row['amount']} / {escape(row['unit'])}</b>"
    )
    description = raw.get("description", repr(raw.get("cells", [])))
    alternate = ""
    if "alternate_unit" in raw:
        alternate = (
            f"<small>Other column · {escape(raw['alternate_amount'])} / "
            f"{escape(raw['alternate_unit'])}</small>"
        )
    style = "bad" if "reason" in row else ""
    return (
        f'<tr class="{style}"><td>{escape(raw.get("code", ""))}'
        f"<small>{escape(location)}</small></td>"
        f"<td>{escape(description)}</td><td>{escape(raw.get('amount', ''))} / "
        f"{escape(raw.get('unit', ''))}{alternate}</td><td>{result}</td></tr>"
    )


def page_image(page):
    scale = min(2, 1800 / max(page.rect.width, page.rect.height))
    import pymupdf

    image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    encoded = base64.b64encode(image.tobytes("png")).decode("ascii")
    return (
        f'<img loading="lazy" alt="Original page {page.number + 1}" '
        f'src="data:image/png;base64,{encoded}">'
    )


def write_review(
    directory: Path,
    filename: str,
    data: bytes,
    source: Source,
    accepted: list,
    rejected: list,
    key: str,
) -> Path:
    suffix = Path(filename).suffix.lower()
    grouped = defaultdict(list)
    for row in sorted(accepted + rejected, key=lambda r: r["source_row"]):
        grouped[row["original"].get("page", "").strip()].append(row)
    label = "Synthetic sample" if source.synthetic else "Unverified source"
    rate_type = (
        "Material" if source.rate_type == "material_reference_rate" else "Composite work item"
    )
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / f"{key}.html"
    start = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>Source review · {escape(source.title)}</title><style>{STYLE}</style>
<main><header><b>{label} · {rate_type} · {escape(source.edition)}</b>
<h1>{escape(source.title)}</h1>
<p>{escape(source.publisher)} · {escape(source.region)} · {escape(filename)}</p>
<p>Effective from {source.effective_from or "unknown"} ·
Until {source.effective_to or "unknown"}</p>
<p>{escape(source.usage_notes)}</p>
<h2>{len(accepted)} passed validation · {len(rejected)} rejected</h2>
<p>Check every code, unit and amount against the original. Confirm the rate basis and
check for missing rows. This preview makes no database changes.</p>
<details><summary>Source and review key</summary>
<small>{escape(str(source.source_url or "Local sample"))} ·
{source.retrieved_at or "No retrieval date"}</small>
<code>SHA-256 · {hashlib.sha256(data).hexdigest()}</code>
<code>Review key · {key}</code><code>{PARSER[suffix]}</code></details></header>"""
    doc = None
    if suffix == ".pdf":
        import pymupdf

        doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        with path.open("w", encoding="utf-8") as out:
            out.write(start)
            for page, rows in grouped.items():
                out.write(
                    f"<section><h2>Page {escape(page) or 'unknown'} · {len(rows)} records</h2>"
                )
                if doc is not None:
                    out.write('<div class="split">' + page_image(doc[int(page) - 1]))
                out.write(
                    '<div class="scroll"><table><thead><tr><th>Item</th><th>Description</th>'
                    "<th>Source rate / unit</th><th>Validation</th></tr></thead><tbody>"
                )
                for row in rows:
                    out.write(render_row(row))
                out.write("</tbody></table></div>")
                if doc is not None:
                    out.write("</div>")
                out.write("</section>")
            out.write("</main></html>")
    finally:
        if doc is not None:
            doc.close()
    return path
