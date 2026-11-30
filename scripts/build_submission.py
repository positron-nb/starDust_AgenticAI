"""Build the Round 1 submission files: abstract HTML (-> PDF via headless Edge/Chrome) and diagram PNG."""
from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "submission"
OUT.mkdir(exist_ok=True)
md = (ROOT / "docs" / "ROUND1_ABSTRACT.md").read_text(encoding="utf-8")
svg = (ROOT / "docs" / "architecture.svg").read_text(encoding="utf-8")
body = markdown.markdown(md, extensions=["extra"])
svg_uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
html = f"""<!doctype html><html><head><meta charset="utf-8"><title>AEGIS-KYA Round 1 Abstract - Team StarDust</title>
<style>
@page {{ size: A4; margin: 15mm 16mm; }}
body {{ font-family: Calibri, 'Segoe UI', Arial, sans-serif; font-size: 10.3pt; line-height: 1.36; color: #1a1a1a; }}
h1 {{ font-family: Cambria, Georgia, serif; font-size: 17pt; margin: 0 0 6px; color: #111; }}
h2 {{ font-family: Cambria, Georgia, serif; font-size: 12pt; margin: 10px 0 3px; color: #111; border-bottom: 0.6px solid #9e9e9e; padding-bottom: 1px; }}
p {{ margin: 3px 0; }} ul, ol {{ margin: 3px 0; padding-left: 20px; }} li {{ margin: 1.5px 0; }}
code {{ font-family: Consolas, monospace; font-size: 9pt; }}
.fig {{ page-break-before: always; text-align: center; }}
.fig img {{ width: 100%; }}
.fig p {{ font-size: 9.5pt; color: #333; }}
</style></head><body>{body}
<div class="fig"><h2>Architecture diagram</h2><img src="{svg_uri}" alt="AEGIS-KYA architecture"/>
<p>AEGIS-KYA five-layer architecture: ingestion, three-class actor detector, deterministic signed-authority checks
(customer mandate + merchant-signed checkout + agent proof), transaction &amp; provenance risk, and the explainable
cost-aware decision engine.</p></div></body></html>"""
(OUT / "abstract.html").write_text(html, encoding="utf-8")
(OUT / "diagram.html").write_text(f'<!doctype html><html><body style="margin:0"><img src="{svg_uri}" width="2400"/></body></html>', encoding="utf-8")

browser = next((p for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                            r"C:\Program Files\Google\Chrome\Application\chrome.exe"] if Path(p).exists()), None)
if browser is None:
    sys.exit("No Edge/Chrome found; open submission/abstract.html and print to PDF manually.")
common = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars"]
subprocess.run(common + ["--no-pdf-header-footer", f"--print-to-pdf={OUT / 'StarDust_AEGIS-KYA_Round1_Abstract.pdf'}",
                         (OUT / "abstract.html").as_uri()], check=True, timeout=120)
subprocess.run(common + ["--window-size=2400,1520", f"--screenshot={OUT / 'StarDust_AEGIS-KYA_Architecture.png'}",
                         (OUT / "diagram.html").as_uri()], check=True, timeout=120)
# Finals technical report (must stay within 6 pages)
rep = markdown.markdown((ROOT / "docs" / "TECHNICAL_REPORT.md").read_text(encoding="utf-8"), extensions=["extra"])
css = html.split("<style>")[1].split("</style>")[0].replace("font-size: 10.3pt", "font-size: 9.4pt")
css += " table { border-collapse: collapse; font-size: 8.6pt; margin: 4px 0; } td, th { border: 0.6px solid #bdbdbd; padding: 2px 5px; } th { background: #f5f5f5; } blockquote { margin: 4px 0; padding: 4px 8px; background: #f7f7f7; border: 0.6px solid #d0d0d0; } pre { font-size: 8pt; }"
(OUT / "report.html").write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>AEGIS-KYA Technical Report - Team StarDust</title><style>{css}</style></head><body>{rep}</body></html>", encoding="utf-8")
subprocess.run(common + ["--no-pdf-header-footer", f"--print-to-pdf={OUT / 'StarDust_AEGIS-KYA_Technical_Report.pdf'}",
                         (OUT / "report.html").as_uri()], check=True, timeout=120)
for name in ("StarDust_AEGIS-KYA_Round1_Abstract.pdf", "StarDust_AEGIS-KYA_Technical_Report.pdf"):
    print(name, "pages:", (OUT / name).read_bytes().count(b"/Type /Page") - (OUT / name).read_bytes().count(b"/Type /Pages"))
for f in sorted(OUT.iterdir()):
    print(f.name, f.stat().st_size)
