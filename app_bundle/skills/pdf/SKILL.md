---
name: pdf
description: Read, review, and generate PDF documents with visual-fidelity checks and robust extraction workflow.
---

Use this skill when handling PDF sources for Stage-1 input parsing or report generation.

When to use:
1. Read or review PDF content where layout and visuals matter.
2. Create PDFs programmatically with reliable formatting.
3. Validate final rendering before delivery.

Workflow:
1. Prefer visual review by rendering PDF pages to PNG and inspect page quality.
2. Use `reportlab` for generating new PDF documents.
3. Use `pdfplumber` (or `pypdf`) for text extraction and quick checks.
4. Re-render after updates and verify spacing, alignment, and legibility.

Temp/output conventions:
1. Use `tmp/pdfs/` for intermediate files and clean up when done.
2. Use `output/pdf/` for final artifacts in this repo.
3. Keep filenames stable and descriptive.

Dependencies (install if missing):
1. Prefer `uv`:
   `uv pip install reportlab pdfplumber pypdf`
2. Fallback:
   `python3 -m pip install reportlab pdfplumber pypdf`
3. Rendering tools:
   - macOS: `brew install poppler`
   - Ubuntu/Debian: `sudo apt-get install -y poppler-utils`

Rendering command:
`pdftoppm -png $INPUT_PDF $OUTPUT_PREFIX`

Quality expectations:
1. Keep typography, spacing, hierarchy, and margins consistent.
2. Avoid clipping, overlap, broken tables, and unreadable glyphs.
3. Ensure charts/tables/images are sharp and labeled.
4. Use ASCII hyphens only.
5. Keep citations/references human-readable.

Final checks:
1. Do not deliver until visual rendering checks pass.
2. Confirm headers/footers/page numbers and section transitions.
3. Remove or organize intermediate files.

Source:
- `https://skills.sh/openai/skills/pdf`
