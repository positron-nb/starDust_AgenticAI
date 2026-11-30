// Writes the deck's colour scheme and theme name into ppt/theme/theme*.xml.
// pptxgenjs cannot write theme colours itself, so scheme colours would otherwise
// fall back to Office's stock palette. Uses jszip, which ships with pptxgenjs.
const fs = require("fs");
const JSZip = require("jszip");

const SLOTS = ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3",
  "accent4", "accent5", "accent6", "hlink", "folHlink"];

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
  .replace(/>/g, "&gt;").replace(/"/g, "&quot;");

async function applyTheme(file, theme) {
  for (const k of SLOTS) {
    if (!/^[0-9A-Fa-f]{6}$/.test(theme.colors[k] || "")) throw new Error(`theme colour ${k} must be 6-digit hex`);
  }
  const zip = await JSZip.loadAsync(fs.readFileSync(file));
  const parts = Object.keys(zip.files).filter((p) => /^ppt\/theme\/theme\d+\.xml$/.test(p));
  for (const p of parts) {
    let xml = await zip.file(p).async("string");
    for (const k of SLOTS) {
      xml = xml.replace(new RegExp(`<a:${k}>[\\s\\S]*?</a:${k}>`),
        `<a:${k}><a:srgbClr val="${theme.colors[k].toUpperCase()}"/></a:${k}>`);
    }
    xml = xml.replace(/(<a:theme\b[^>]*\bname=")[^"]*"/, `$1${esc(theme.name)}"`)
      .replace(/(<a:clrScheme\b[^>]*\bname=")[^"]*"/, `$1${esc(theme.name)}"`);
    zip.file(p, xml);
  }
  // Re-pack without folder entries (PowerPoint and cloud viewers dislike them).
  const out = new JSZip();
  for (const [name, entry] of Object.entries(zip.files)) {
    if (!entry.dir) out.file(name, await entry.async("uint8array"), { createFolders: false });
  }
  fs.writeFileSync(file, await out.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
}

module.exports = { applyTheme };
