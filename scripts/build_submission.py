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
body {{ font-family: Calibri, 'Segoe UI', Arial, sans-serif; font-size: 10.3pt; line-height: 1.34; color: #111; }}
h1 {{ font-size: 15pt; margin: 0 0 4px; color: #0b2a5b; }}
h2 {{ font-size: 11.2pt; margin: 9px 0 3px; color: #0b2a5b; border-bottom: 1px solid #c9d3e3; }}
p {{ margin: 3px 0; }} ul, ol {{ margin: 3px 0; padding-left: 20px; }} li {{ margin: 1.5px 0; }}
code {{ font-family: Consolas, monospace; font-size: 9pt; }}
.fig {{ page-break-before: always; text-align: center; }}
.fig img {{ width: 100%; }}
.fig p {{ font-size: 9.5pt; color: #333; }}
</style></head><body>{body}
<div class="fig"><h2>Architecture diagram</h2><img src="{svg_uri}" alt="AEGIS-KYA architecture"/>
<p>AEGIS-KYA five-layer architecture: ingestion, three-class actor detector, deterministic signed-mandate verifier,
transaction &amp; provenance risk, and the explainable cost-aware decision engine.</p></div></body></html>"""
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
for f in sorted(OUT.iterdir()):
    print(f.name, f.stat().st_size)
