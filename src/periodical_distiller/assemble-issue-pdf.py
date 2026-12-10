"""Assemble full-issue PDFs from SIP article PDFs, for human review.

The merged PDF is a review convenience.  It is NOT part of the SIP and is NOT
produced by the pipeline: assembly of full issues happens at Veridian ingest.
Output is written to a separate review directory, never inside a SIP.

Article order follows ``SIPManifest.articles``, the same order the METS
compiler uses for ORDER and the logical structMap.
"""

import argparse
import logging
import sys
from pathlib import Path

import fitz  # PyMuPDF
from lxml import etree

from schemas.sip import SIPManifest

DEFAULT_SIP_DIR = Path("./workspace/sips")
DEFAULT_REVIEW_DIR = Path("./workspace/review")
MODS_NS = "http://www.loc.gov/mods/v3"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def article_title(sip_path: Path, mods_path: str | None, ceo_id: str) -> str:
    """Return the article title from its MODS file, falling back to the CEO id."""
    fallback = f"Article {ceo_id}"
    if not mods_path:
        return fallback
    try:
        root = etree.parse(str(sip_path / mods_path)).getroot()
        el = root.find(f"{{{MODS_NS}}}titleInfo/{{{MODS_NS}}}title")
        return el.text if el is not None and el.text else fallback
    except (OSError, etree.XMLSyntaxError) as e:
        logger.warning(f"Could not read MODS for article {ceo_id}: {e}")
        return fallback


def assemble_issue(sip_path: Path, output_path: Path) -> int:
    """Merge a SIP's article PDFs into one bookmarked PDF.

    Returns the number of articles merged (0 means nothing was written).
    """
    manifest = SIPManifest.model_validate_json((sip_path / "sip-manifest.json").read_text())

    merged = fitz.open()
    toc: list[list] = []
    count = 0
    for article in manifest.articles:
        pdf = sip_path / article.pdf_path if article.pdf_path else None
        if pdf is None or not pdf.exists():
            logger.warning(f"{manifest.id}: no PDF for article {article.ceo_id}, skipping")
            continue
        start = merged.page_count + 1
        with fitz.open(str(pdf)) as src:
            merged.insert_pdf(src)
        toc.append([1, article_title(sip_path, article.mods_path, article.ceo_id), start])
        count += 1

    if count:
        merged.set_toc(toc)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        merged.save(str(output_path))
    merged.close()
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dates", nargs="*", help="Issue dates (default: all SIPs)")
    parser.add_argument("--sip-dir", type=Path, default=DEFAULT_SIP_DIR)
    parser.add_argument("--review-dir", type=Path, default=DEFAULT_REVIEW_DIR)
    args = parser.parse_args(argv)

    if args.dates:
        sip_paths = [args.sip_dir / d for d in args.dates]
    else:
        sip_paths = sorted(
            p for p in args.sip_dir.iterdir() if p.is_dir() and (p / "sip-manifest.json").exists()
        )
    if not sip_paths:
        print("No SIPs found.", file=sys.stderr)
        return 1

    failures = 0
    for sip_path in sip_paths:
        if not (sip_path / "sip-manifest.json").exists():
            logger.warning(f"{sip_path.name}: no sip-manifest.json, skipping")
            failures += 1
            continue
        out = args.review_dir / f"{sip_path.name}-issue.pdf"
        n = assemble_issue(sip_path, out)
        if n:
            logger.info(f"{sip_path.name}: {n} articles -> {out}")
        else:
            logger.warning(f"{sip_path.name}: no article PDFs found")
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
