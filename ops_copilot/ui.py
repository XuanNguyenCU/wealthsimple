from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import markdown as md


CSS = """
:root { --bg:#0b0f14; --card:#111827; --text:#e5e7eb; --muted:#9ca3af; --accent:#60a5fa; }
*{box-sizing:border-box}
body{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial; background:var(--bg); color:var(--text)}
a{color:var(--accent); text-decoration:none}
a:hover{text-decoration:underline}
.container{max-width:980px;margin:0 auto;padding:24px}
.header{display:flex;flex-direction:column;gap:6px;margin-bottom:16px}
.card{background:var(--card); border:1px solid rgba(255,255,255,.06); border-radius:16px; padding:18px; margin:14px 0; box-shadow:0 10px 24px rgba(0,0,0,.25)}
.grid{display:grid; grid-template-columns:1fr; gap:14px}
@media(min-width:900px){ .grid{grid-template-columns:1fr 1fr} }
img{max-width:100%; border-radius:12px; border:1px solid rgba(255,255,255,.06)}
small{color:var(--muted)}
table{width:100%; border-collapse:collapse; overflow:hidden; border-radius:12px}
th,td{padding:8px 10px; border-bottom:1px solid rgba(255,255,255,.08)}
th{color:var(--muted); text-align:left; font-weight:600}
code{background:rgba(255,255,255,.06); padding:2px 6px; border-radius:8px}
"""


def _read_md(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def build_static_site(reports_dir: str | Path, out_dir: str | Path, title: str = "Wealthsimple Ops Copilot") -> Dict[str, Path]:
    """
    Converts markdown reports + local images into a simple local HTML/CSS UI.

    Supports:
      - Global reports in reports_dir/
      - Per-account reports in reports_dir/accounts/<slug>/

    No server required: open index.html in a browser.
    """
    rep = Path(reports_dir)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # write css (root)
    (out / "styles.css").write_text(CSS, encoding="utf-8")

    pages: Dict[str, Path] = {"styles": out / "styles.css"}

    # -------- Global images --------
    images_src = rep / "images"
    images_out = out / "images"
    if images_src.exists():
        images_out.mkdir(parents=True, exist_ok=True)
        for p in images_src.glob("*.png"):
            (images_out / p.name).write_bytes(p.read_bytes())

    # -------- Global pages --------
    md_files = [
        ("Daily Brief", "daily_brief.md"),
        ("Monthly Summary", "monthly_summary.md"),
        ("Action Pack", "action_pack.md"),
        ("Anomaly Report", "anomaly_report.md"),
    ]

    global_pages = []
    for label, fname in md_files:
        p = rep / fname
        if not p.exists():
            continue
        html = md.markdown(_read_md(p), extensions=["tables", "fenced_code"])
        page_path = out / f"{Path(fname).stem}.html"
        page_path.write_text(_wrap_page(title, f"All Accounts — {label}", html, nav=md_files), encoding="utf-8")
        pages[f"global_{Path(fname).stem}"] = page_path
        global_pages.append((label, page_path.name))

    # helper: graphs grid
    def _graphs_grid(img_folder: Path, rel_prefix: str) -> str:
        if not img_folder.exists():
            return ""
        imgs = sorted(img_folder.glob("*.png"))
        if not imgs:
            return ""
        cards = []
        for im in imgs:
            cards.append(f"<div class='card'><div><small>{im.name}</small></div><img src='{rel_prefix}{im.name}'/></div>")
        return "<div class='grid'>" + "".join(cards) + "</div>"

    global_graphs_html = _graphs_grid(images_out, "images/")

    # -------- Account sections --------
    accounts_root = rep / "accounts"
    out_accounts_root = out / "accounts"
    account_blocks = ""
    account_index_links = []

    # optional mapping slug->display name
    meta = {}
    meta_path = accounts_root / "accounts_meta.json"
    if meta_path.exists():
        try:
            import json
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}

    if accounts_root.exists():
        for acc_dir in sorted([d for d in accounts_root.iterdir() if d.is_dir()]):
            slug = acc_dir.name
            display = meta.get(slug, slug.replace("-", " ").title())

            # prepare output folders
            a_out = out_accounts_root / slug
            a_out.mkdir(parents=True, exist_ok=True)

            # copy images
            a_img_src = acc_dir / "images"
            a_img_out = a_out / "images"
            if a_img_src.exists():
                a_img_out.mkdir(parents=True, exist_ok=True)
                for p in a_img_src.glob("*.png"):
                    (a_img_out / p.name).write_bytes(p.read_bytes())

            # build account pages
            account_pages = []
            for label, fname in md_files:
                p = acc_dir / fname
                if not p.exists():
                    continue
                html = md.markdown(_read_md(p), extensions=["tables", "fenced_code"])
                page_path = a_out / f"{Path(fname).stem}.html"
                page_path.write_text(
                    _wrap_page(
                        title,
                        f"{display} — {label}",
                        html,
                        nav=md_files,
                        home_href="../../index.html",
                        css_href="../../styles.css",
                    ),
                    encoding="utf-8",
                )
                pages[f"{slug}_{Path(fname).stem}"] = page_path
                account_pages.append((label, page_path.name))

            # account index page (graphs + links)
            a_graphs_html = _graphs_grid(a_img_out, "images/")
            links = "".join([f"<li><a href='{name}'>{label}</a></li>" for label, name in account_pages]) or "<li><small>No pages generated.</small></li>"
            a_index_body = f"""
<div class='header'>
  <div><a href='../../index.html'>&larr; Home</a></div>
  <h1 style='margin:0'>{display}</h1>
  <small>Account-specific operational view.</small>
</div>
<div class='card'>
  <h2 style='margin-top:0'>Reports</h2>
  <ul>{links}</ul>
</div>
<div class='card'>
  <h2 style='margin-top:0'>Trends</h2>
  {a_graphs_html if a_graphs_html else '<small>No graphs found for this account.</small>'}
</div>
"""
            (a_out / "index.html").write_text(_wrap_shell(title, a_index_body, css_href="../../styles.css"), encoding="utf-8")
            pages[f"{slug}_index"] = a_out / "index.html"

            account_index_links.append((display, f"accounts/{slug}/index.html"))

        if account_index_links:
            items = "".join([f"<li><a href='{href}'>{name}</a></li>" for name, href in account_index_links])
            account_blocks = f"<div class='card'><h2 style='margin-top:0'>Accounts</h2><ul>{items}</ul></div>"

    # -------- Root index --------
    links = "".join([f"<li><a href='{name}'>{label}</a></li>" for label, name in global_pages]) or "<li><small>No pages generated.</small></li>"
    index_body = f"""
<div class='header'>
  <h1 style='margin:0'>{title}</h1>
  <small>Local UI generated from Wealthsimple CSV exports. AI drafts; you execute irreversible actions.</small>
</div>
<div class='card'>
  <h2 style='margin-top:0'>All-accounts reports</h2>
  <ul>{links}</ul>
</div>
{account_blocks if account_blocks else ''}
<div class='card'>
  <h2 style='margin-top:0'>All-accounts trends</h2>
  {global_graphs_html if global_graphs_html else '<small>No graphs found. Run report generation with graphs enabled.</small>'}
</div>
"""
    (out / "index.html").write_text(_wrap_shell(title, index_body, css_href="styles.css"), encoding="utf-8")
    pages["index"] = out / "index.html"

    return pages


def _wrap_shell(title: str, body_html: str, css_href: str = 'styles.css') -> str:
    return f"""<!doctype html>
<html lang='en'>
<head>
<meta charset='utf-8'/>
<meta name='viewport' content='width=device-width, initial-scale=1'/>
<title>{title}</title>
<link rel='stylesheet' href='{css_href}'/>
</head>
<body>
  <div class='container'>
    {body_html}
  </div>
</body>
</html>
"""


def _wrap_page(site_title: str, page_title: str, content_html: str, nav: List[tuple[str,str]], home_href: str = 'index.html', css_href: str = 'styles.css') -> str:
    nav_links = []
    for label, fname in nav:
        stem = Path(fname).stem
        nav_links.append(f"<a href='{stem}.html'>{label}</a>")
    nav_html = " &nbsp;|&nbsp; ".join(nav_links)
    body = f"""
<div class='header'>
  <div><a href='{home_href}'>&larr; Home</a></div>
  <h1 style='margin:0'>{page_title}</h1>
  <small>{nav_html}</small>
</div>
<div class='card'>
{content_html}
</div>
"""
    return _wrap_shell(site_title, body, css_href=css_href)
