# Third-party notices

Original beleg-viewer application code and documentation: Copyright 2026 Michael Zehetleitner. Licensed under GNU Affero General Public License version 3 only (SPDX: AGPL-3.0-only); see LICENSE. Third-party components retain their own terms. Company use is allowed; input documents and ordinary user data remain private and are not relicensed as application source. Project contact: GitHub Issues.

This source copy contains no Python environment, dependency wheels, executable tools, model weights or private corpus. Install independently downloaded components intact with their upstream license files. Any future binary/container redistribution needs the licenses, notices and corresponding-source material for the exact files shipped; this inventory does not clear such a distribution.

## Dependency licensing status

The source-release review found compatible declared routes for MIT, BSD, Apache-2.0, Python Software Foundation and applicable Mozilla/lesser-license components. PyMuPDF/MuPDF uses its AGPL route; an alternative commercial license is optional. Keep all upstream notices. The inherited Secret Labs permissions in regex remain unresolved: [the upstream clarification question](https://github.com/mrabarnett/mrab-regex/issues/622). The maintainer accepts the documented uncertainty for this public source alpha while continuing clarification; an authoritative resolution is not a prerequisite for this source release. Compatibility remains unresolved. This acceptance does not clear redistribution of a bundled binary or container environment.

Docling's Heron model is Apache-2.0; the pinned TableFormer v2.3.0 model uses Community Data License Agreement Permissive 2.0. Neither model is bundled. OCR tools, Git, Dolt, uv and optional GROBID are installed separately and retain their own licenses. Development dependencies are included in the lock inventory; they are not needed for end-user runtime.

## Exact locked external package versions

The table includes platform-conditional and development entries; it does not claim every entry is installed on macOS. See uv.lock for markers, artifact URLs and hashes. Preserve each downloaded distribution's complete license tree.

| Package | Version |
|---|---|
| annotated-types | 0.8.0 |
| anyio | 4.15.1 |
| certifi | 2026.11.20 |
| charset-normalizer | 3.5.1 |
| colorama | 0.4.6 |
| h11 | 0.16.0 |
| httpcore2 | 2.13.1 |
| httpx2 | 2.13.1 |
| httpx2-jsfetch | 1.0 |
| idna | 3.20 |
| iniconfig | 2.3.0 |
| jiter | 0.17.0 |
| numpy | 2.5.3 |
| openai | 3.19.2 |
| packaging | 26.3 |
| pluggy | 1.6.0 |
| pydantic | 2.13.5 |
| pydantic-core | 2.46.5 |
| pygments | 2.21.0 |
| pymupdf | 1.28.2 |
| pypdf | 7.1.0 |
| pytest | 9.1.1 |
| regex | 2026.9.10 |
| requests | 2.34.2 |
| ruff | 0.16.9 |
| sniffio | 1.3.1 |
| sqlite-vec | 0.1.9 |
| tiktoken | 0.14.0 |
| truststore | 0.10.4 |
| typing-extensions | 4.16.0 |
| typing-inspection | 0.4.4 |
| urllib3 | 2.8.0 |

## Bundled PDF.js 4.8.69

Copyright 2024 Mozilla Foundation. The retained pdf.min.mjs and pdf.worker.min.mjs files keep their Apache-2.0 headers and bytes. Full license: src/beleg_viewer/static/vendor/pdfjs/LICENSE. Upstream preferred source and build material: https://github.com/mozilla/pdf.js/tree/v4.8.69 ; release distribution: https://www.npmjs.com/package/pdfjs-dist/v/4.8.69 . Upstream build instructions: https://github.com/mozilla/pdf.js/blob/v4.8.69/README.md . The application modifies neither bundled file. Both minified files were compared byte-for-byte with the published pdfjs-dist 4.8.69 distribution and match. Their preferred source/build material is in the exact Mozilla source tag above.
