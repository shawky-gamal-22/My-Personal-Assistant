import tkinter as tk

from mydigitaltwin.markdown_renderer import (
    CodeBlockCard,
    MarkdownTable,
    MarkdownTextRenderer,
    normalize_markdown_text,
    parse_markdown_blocks,
    parse_table_alignments,
    replace_br_tags,
    split_table_row,
    tokenize_inline_markdown,
)


def test_markdown_normalization_and_br_tags():
    assert normalize_markdown_text("1️⃣ **Foundations**") == "1. **Foundations**"
    assert replace_br_tags("a<br>b<BR/>c<br />d") == "a\nb\nc\nd"


def test_table_parsing_helpers():
    assert split_table_row("| Stage | `a | b` | Escaped \\| pipe |") == [
        "Stage",
        "`a | b`",
        "Escaped | pipe",
    ]
    assert parse_table_alignments("| :--- | :---: | ---: | ---") == [
        "left",
        "center",
        "right",
        "left",
    ]
    assert parse_table_alignments("| not | a | separator |") is None


def test_parse_markdown_blocks_complex_document():
    doc = """## 🎧 Audio Processing 101

> Focus on **fundamentals** first.

| Stage | What to Learn | Key Topics |
| --- | :--- | ---: |
| 1️⃣ **Foundations** | Basics of sound | • Waveform<br>• *FFT* |

- [x] Read *DSP Guide*
  - Sub-item with `numpy`
1. Build filter

---

```python
def gain(x, db):
    return x * (10 ** (db / 20))
```
"""
    blocks = parse_markdown_blocks(doc)
    types = [b["type"] for b in blocks]
    assert "heading" in types
    assert "blockquote" in types
    assert "table" in types
    assert "list_item" in types
    assert "hr" in types
    assert "code" in types

    table = next(b for b in blocks if b["type"] == "table")
    assert table["headers"] == ["Stage", "What to Learn", "Key Topics"]
    assert table["alignments"] == ["left", "left", "right"]
    assert table["rows"][0][0] == "1. **Foundations**"
    assert "<br>" in table["rows"][0][2]

    code = next(b for b in blocks if b["type"] == "code")
    assert code["lang"] == "python"
    assert "def gain(x, db):" in code["code"]


def test_inline_markdown_tokenization():
    tokens = tokenize_inline_markdown(
        "Use `my_var_name` and **bold** plus *italic* [Docs](https://example.com) ~~old~~<br>next"
    )
    kinds = [(k, v) for k, v, _ in tokens]
    assert ("code", "my_var_name") in kinds
    assert ("bold", "bold") in kinds
    assert ("italic", "italic") in kinds
    assert ("link", "Docs") in kinds
    assert ("strike", "old") in kinds
    assert any(k == "text" and "\nnext" in v for k, v, _ in tokens)


def test_markdown_renderer_embeds_tables_and_code_cards(tk_root):
    root = tk.Toplevel(tk_root)
    root.geometry("900x600")
    root.withdraw()
    try:
        text = tk.Text(root, wrap="word")
        text.pack(fill="both", expand=True)
        renderer = MarkdownTextRenderer(text)

        sample = (
            "## Roadmap\n\n"
            "| Stage | Topics | Resources |\n"
            "| --- | --- | --- |\n"
            "| 1️⃣ **Foundations** | • Waveform<br>• Sampling | *DSP Guide* |\n\n"
            "```python\nprint('ok')\n```\n\n"
            "See [Guide](https://example.com) for details.\n"
        )
        renderer.render(sample)
        root.update_idletasks()

        tables = [w for w, kind in renderer._embedded_widgets if kind == "table"]
        codes = [w for w, kind in renderer._embedded_widgets if kind == "code"]
        assert len(tables) == 1 and isinstance(tables[0], MarkdownTable)
        assert len(codes) == 1 and isinstance(codes[0], CodeBlockCard)

        # Check table cell content has <br> converted to newline and 1️⃣ normalized
        cell_texts = [cell.get("1.0", "end-1c") for cell, _ in tables[0]._cell_widgets]
        assert any("1. Foundations" in c for c in cell_texts)
        assert any("• Waveform\n• Sampling" in c for c in cell_texts)
        assert not any("<br>" in c for c in cell_texts)

        # Check link text rendered cleanly
        full_text = text.get("1.0", "end-1c")
        assert "Roadmap" in full_text
        assert "See Guide for details." in full_text
    finally:
        root.destroy()

