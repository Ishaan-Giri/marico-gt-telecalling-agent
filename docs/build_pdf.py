#!/usr/bin/env python3
"""Build docs/business-case.pdf from deliverables B–E.

Needs the `markdown` package and Google Chrome (or Chromium). Run from the project root:
    python3 docs/build_pdf.py
"""
import datetime as dt
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

DOCS = Path(__file__).resolve().parent
PARTS = ['B_architecture.md', 'C_business_logic.md', 'D_business_impact.md', 'E_roadmap.md']

CSS = """
@page { size: A4; margin: 18mm 17mm 18mm 17mm; }
* { box-sizing: border-box; }
body { font-family: 'Inter', 'Noto Sans', 'Noto Sans Devanagari', 'DejaVu Sans', sans-serif; color: #17302b;
       font-size: 10pt; line-height: 1.5; margin: 0; }
h1 { font-size: 20pt; color: #0f3d35; margin: 0 0 10pt; padding-bottom: 6pt; border-bottom: 2px solid #1f7a63; }
h2 { font-size: 13pt; color: #0f3d35; margin: 16pt 0 6pt; break-after: avoid; }
h3 { font-size: 11pt; margin: 12pt 0 4pt; break-after: avoid; }
p, ul, ol { margin: 0 0 7pt; }
li { margin-bottom: 2pt; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 10pt; font-size: 8.6pt; break-inside: auto; }
tr { break-inside: avoid; }
th { background: #e6f2ee; color: #0f3d35; text-align: left; font-weight: 600; }
th, td { border: 1px solid #c9ddd6; padding: 4pt 5pt; vertical-align: top; }
code { font-family: 'DejaVu Sans Mono', monospace; font-size: 8.4pt; background: #f1f5f4; padding: 0 2pt; border-radius: 2pt; }
pre { background: #f1f5f4; padding: 7pt 9pt; border-radius: 4pt; font-size: 8pt; line-height: 1.35; white-space: pre-wrap;
      break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { margin: 6pt 0; padding: 4pt 10pt; border-left: 3px solid #1f7a63; background: #f4f9f7; }
a { color: #1f7a63; text-decoration: none; }
.part { break-before: page; }
.cover { height: 255mm; display: flex; flex-direction: column; justify-content: space-between; }
.cover .brand { font-size: 10pt; letter-spacing: .14em; text-transform: uppercase; color: #1f7a63; font-weight: 700; }
.cover h1 { font-size: 30pt; border: 0; line-height: 1.15; margin: 14pt 0 10pt; }
.cover .lede { font-size: 12pt; max-width: 135mm; color: #33504a; }
.cover table { font-size: 10pt; margin-top: 16pt; }
.cover td:first-child { width: 14mm; font-weight: 700; color: #1f7a63; }
.cover .foot { font-size: 9pt; color: #55716b; border-top: 1px solid #c9ddd6; padding-top: 8pt; }
"""


def title(md):
    return next(line[2:].strip() for line in md.splitlines() if line.startswith('# '))


def main():
    chrome = next((shutil.which(c) for c in ('google-chrome', 'chromium', 'chromium-browser', 'microsoft-edge')
                   if shutil.which(c)), None)
    if not chrome:
        sys.exit('Chrome or Chromium is needed to print the PDF.')
    sources = [(DOCS / name).read_text(encoding='utf-8') for name in PARTS]
    contents = ''.join(f'<tr><td>{t.split(".")[0]}</td><td>{t.split(". ", 1)[1]}</td></tr>'
                       for t in map(title, sources))
    cover = f"""<section class="cover"><div>
      <div class="brand">Tradevoice · Marico General Trade</div>
      <h1>AI-powered General Trade telecalling</h1>
      <p class="lede">Business case and design for an outbound AI sales agent that calls retailers in their own language,
      recommends from purchase history, and hands a confirmed, stock-checked order to the distributor.</p>
      <table>{contents}</table>
      <p style="margin-top:14pt">Deliverable A, the working prototype, accompanies this document. See the README and the demo run sheet.</p>
    </div><div class="foot">Prepared {dt.date.today():%d %B %Y}. All retailer, product and stock figures come from the supplied
    synthetic workbook. Cost and impact figures for production are labelled assumptions.</div></section>"""
    body = cover + ''.join(
        f'<section class="part">{markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])}</section>'
        for md in sources)
    html = f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Tradevoice business case</title>' \
           f'<style>{CSS}</style></head><body>{body}</body></html>'
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / 'business-case.html'
        page.write_text(html, encoding='utf-8')
        out = DOCS / 'business-case.pdf'
        subprocess.run([chrome, '--headless=new', '--no-sandbox', '--disable-gpu', '--no-pdf-header-footer',
                        f'--user-data-dir={tmp}/profile', f'--print-to-pdf={out}', page.as_uri()],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    print(f'Wrote {out} ({out.stat().st_size // 1024} KB)')


if __name__ == '__main__':
    main()
