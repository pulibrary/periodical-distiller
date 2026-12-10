"""Tests for the review-only issue PDF assembler."""

import importlib.util
from pathlib import Path

import fitz

from schemas.sip import SIPArticle, SIPManifest

_SCRIPT = Path(__file__).parent.parent / "src" / "periodical_distiller" / "assemble-issue-pdf.py"
_spec = importlib.util.spec_from_file_location("assemble_issue_pdf", _SCRIPT)
assemble = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(assemble)

MODS = (
    '<mods xmlns="http://www.loc.gov/mods/v3">'
    "<titleInfo><title>{title}</title></titleInfo></mods>"
)


def _make_pdf(path: Path, pages: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page()
    doc.save(str(path))
    doc.close()


def _make_sip(root: Path) -> Path:
    sip = root / "sips" / "2026-01-29"
    articles = []
    for ceo_id, pages, title in [("1", 2, "First"), ("2", 1, "Second"), ("3", 3, None)]:
        base = sip / "articles" / ceo_id
        _make_pdf(base / "article.pdf", pages)
        mods = None
        if title:
            (base / "mods.xml").write_text(MODS.format(title=title))
            mods = f"articles/{ceo_id}/mods.xml"
        articles.append(
            SIPArticle(ceo_id=ceo_id, pdf_path=f"articles/{ceo_id}/article.pdf", mods_path=mods)
        )
    articles.append(SIPArticle(ceo_id="4"))  # no PDF: skipped
    manifest = SIPManifest(id="2026-01-29", pip_id="2026-01-29", articles=articles)
    (sip / "sip-manifest.json").write_text(manifest.model_dump_json())
    return sip


def test_assemble_merges_in_manifest_order_with_bookmarks(tmp_path):
    sip = _make_sip(tmp_path)
    out = tmp_path / "review" / "2026-01-29-issue.pdf"

    assert assemble.assemble_issue(sip, out) == 3

    with fitz.open(str(out)) as doc:
        assert doc.page_count == 6
        assert doc.get_toc() == [
            [1, "First", 1],
            [1, "Second", 3],
            [1, "Article 3", 4],
        ]


def test_main_writes_outside_sip(tmp_path):
    sip = _make_sip(tmp_path)
    before = sorted(p.relative_to(sip) for p in sip.rglob("*"))
    review = tmp_path / "review"

    rc = assemble.main(["--sip-dir", str(sip.parent), "--review-dir", str(review)])

    assert rc == 0
    assert (review / "2026-01-29-issue.pdf").exists()
    assert sorted(p.relative_to(sip) for p in sip.rglob("*")) == before


def test_main_no_sips_returns_error(tmp_path):
    (tmp_path / "sips").mkdir()
    assert assemble.main(["--sip-dir", str(tmp_path / "sips")]) == 1
