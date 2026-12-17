# Fonts

`NotoColorEmoji-Regular.ttf` — Noto Color Emoji, version 2.055 (SIL Open Font
License 1.1; see `OFL.txt`).  Unmodified copy from
<https://github.com/google/fonts/tree/main/ofl/notocoloremoji>.

Used only by `PDFTransformer`, which declares it with `@font-face` when
rendering article PDFs, so emoji render identically on every machine instead of
depending on whatever emoji font the host has (Apple Color Emoji on a Mac, none
on a typical Linux box).  It is not copied into SIPs.

Keep the file intact: WeasyPrint draws these glyphs from the font's `SVG `
table (about 20 MB of the file); removing it makes emoji render blank.
