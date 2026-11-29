import re
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable
import webbrowser


BACKGROUND = "#0f1117"
PANEL = "#1b1f2a"
PANEL_ALT = "#161a24"
PANEL_ELEVATED = "#222736"
PANEL_HOVER = "#272d3d"
BORDER = "#2a3040"
TEXT = "#f3f4f6"
TEXT_SECONDARY = "#c4c9d4"
MUTED = "#8790a2"
ACCENT = "#8b7cff"
ACCENT_SOFT = "#252242"
GREEN = "#62d69b"
CODE_BG = "#141720"
LINK_COLOR = "#9d92ff"

_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_KEYCAP_RE = re.compile(r"([0-9#*])\ufe0f?\u20e3")
_TABLE_SEP_RE = re.compile(
    r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*(?::?-{2,}:?\s*\|?)?\s*$"
)
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")
_HR_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$")
_TASK_RE = re.compile(r"^(\s*)[-*+]\s+\[([ xX])\]\s+(.*)$")
_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)(\d+[.)])\s+(.*)$")
_INLINE_RE = re.compile(
    r"(``[^`]+``"
    r"|`[^`\n]+`"
    r"|\[[^\]]+\]\([^)\s]+(?:\s+\"[^\"]*\")?\)"
    r"|https?://[^\s<>)\]]+"
    r"|\*\*\*[^*\n]+\*\*\*"
    r"|___[^_\n]+___"
    r"|\*\*[^*\n]+\*\*"
    r"|__[^_\n]+__"
    r"|~~[^~\n]+~~"
    r"|\*(?!\s)[^*\n]+(?<!\s)\*"
    r"|(?<!\w)_(?!\s)[^_\n]+(?<!\s)_(?!\w))"
)


def normalize_markdown_text(text: str) -> str:
    """Normalize line endings and keycap emojis that Tk cannot render cleanly."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return _KEYCAP_RE.sub(r"\1.", normalized)


def replace_br_tags(text: str) -> str:
    """Convert HTML <br> tags into literal newlines."""
    return _BR_RE.sub("\n", text or "")


def strip_inline_markers(text: str) -> str:
    """Return plain readable text without inline Markdown syntax for width estimation."""
    cleaned = replace_br_tags(text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"``([^`]+)``|`([^`]+)`", r"\1\2", cleaned)
    cleaned = re.sub(r"\*\*\*([^*]+)\*\*\*|___([^_]+)___", r"\1\2", cleaned)
    cleaned = re.sub(r"\*\*([^*]+)\*\*|__([^_]+)__", r"\1\2", cleaned)
    cleaned = re.sub(r"~~([^~]+)~~", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    return cleaned


def split_table_row(line: str) -> list[str]:
    """Split a Markdown pipe-table row respecting escaped pipes and backtick code."""
    raw = line.strip()
    if raw.startswith("|"):
        raw = raw[1:]
    if raw.endswith("|") and not raw.endswith("\\|"):
        raw = raw[:-1]

    cells: list[str] = []
    current: list[str] = []
    in_code = False
    escaped = False

    for ch in raw:
        if escaped:
            if ch != "|":
                current.append("\\")
            current.append(ch)
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == "`":
            in_code = not in_code
            current.append(ch)
            continue
        if ch == "|" and not in_code:
            cells.append("".join(current).strip())
            current.clear()
            continue
        current.append(ch)

    if escaped:
        current.append("\\")
    cells.append("".join(current).strip())
    return cells


def parse_table_alignments(separator_line: str) -> list[str] | None:
    """Return column alignments if separator_line is a valid GFM table delimiter row."""
    if "|" not in separator_line or not _TABLE_SEP_RE.match(separator_line):
        return None
    parts = split_table_row(separator_line)
    if not parts:
        return None
    alignments: list[str] = []
    for part in parts:
        token = part.strip()
        if not re.match(r"^:?-{2,}:?$", token):
            return None
        if token.startswith(":") and token.endswith(":"):
            alignments.append("center")
        elif token.endswith(":"):
            alignments.append("right")
        else:
            alignments.append("left")
    return alignments


def _pad_row(cells: list[str], col_count: int) -> list[str]:
    if len(cells) < col_count:
        return cells + [""] * (col_count - len(cells))
    return cells[:col_count]


def parse_markdown_blocks(content: str) -> list[dict]:
    """Parse Markdown text into structured block elements."""
    normalized = normalize_markdown_text(content).rstrip()
    if not normalized:
        return []

    lines = normalized.split("\n")
    blocks: list[dict] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 1. Fenced code block (``` or ~~~)
        fence_match = re.match(r"^\s*(```+|~~~+)\s*([A-Za-z0-9_+#.-]*)\s*$", line)
        if fence_match:
            fence = fence_match.group(1)
            fence_char = fence[0]
            fence_len = len(fence)
            lang = fence_match.group(2).strip()
            code_lines: list[str] = []
            i += 1
            while i < len(lines):
                close_match = re.match(
                    rf"^\s*{re.escape(fence_char)}{{{fence_len},}}\s*$", lines[i]
                )
                if close_match:
                    i += 1
                    break
                code_lines.append(lines[i])
                i += 1
            blocks.append({"type": "code", "lang": lang, "code": "\n".join(code_lines)})
            continue

        # 2. Blank line
        if not stripped:
            if blocks and blocks[-1]["type"] != "blank":
                blocks.append({"type": "blank"})
            i += 1
            continue

        # 3. GFM table (header line with | followed by separator row)
        if "|" in line and i + 1 < len(lines):
            alignments = parse_table_alignments(lines[i + 1])
            if alignments is not None:
                headers = split_table_row(line)
                col_count = max(len(headers), len(alignments))
                headers = _pad_row(headers, col_count)
                if len(alignments) < col_count:
                    alignments = alignments + ["left"] * (col_count - len(alignments))
                else:
                    alignments = alignments[:col_count]
                rows: list[list[str]] = []
                i += 2
                while i < len(lines):
                    row_line = lines[i]
                    if not row_line.strip() or "|" not in row_line:
                        break
                    if parse_table_alignments(row_line) is not None:
                        break
                    rows.append(_pad_row(split_table_row(row_line), col_count))
                    i += 1
                blocks.append(
                    {
                        "type": "table",
                        "headers": headers,
                        "alignments": alignments,
                        "rows": rows,
                    }
                )
                continue

        # 4. Horizontal rule
        if _HR_RE.match(stripped):
            blocks.append({"type": "hr"})
            i += 1
            continue

        # 5. Heading (# to ####)
        heading_match = _HEADING_RE.match(line)
        if heading_match:
            blocks.append(
                {
                    "type": "heading",
                    "level": len(heading_match.group(1)),
                    "text": heading_match.group(2),
                }
            )
            i += 1
            continue

        # 6. Blockquote (> ...)
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            blocks.append({"type": "blockquote", "lines": quote_lines})
            continue

        # 7. Task list item
        task_match = _TASK_RE.match(line)
        if task_match:
            indent = len(task_match.group(1).replace("\t", "  ")) // 2
            checked = task_match.group(2).lower() == "x"
            blocks.append(
                {
                    "type": "list_item",
                    "ordered": False,
                    "indent": indent,
                    "marker": "☑  " if checked else "☐  ",
                    "text": task_match.group(3),
                }
            )
            i += 1
            continue

        # 8. Unordered list item
        ul_match = _UL_RE.match(line)
        if ul_match:
            indent = len(ul_match.group(1).replace("\t", "  ")) // 2
            bullets = ("•  ", "◦  ", "▪  ")
            marker = bullets[min(indent, len(bullets) - 1)]
            blocks.append(
                {
                    "type": "list_item",
                    "ordered": False,
                    "indent": indent,
                    "marker": marker,
                    "text": ul_match.group(2),
                }
            )
            i += 1
            continue

        # 9. Ordered list item
        ol_match = _OL_RE.match(line)
        if ol_match:
            indent = len(ol_match.group(1).replace("\t", "  ")) // 2
            num = ol_match.group(2).rstrip(")")
            if not num.endswith("."):
                num += "."
            blocks.append(
                {
                    "type": "list_item",
                    "ordered": True,
                    "indent": indent,
                    "marker": f"{num} ",
                    "text": ol_match.group(3),
                }
            )
            i += 1
            continue

        # 10. Normal paragraph line
        blocks.append({"type": "paragraph", "text": line})
        i += 1

    while blocks and blocks[-1]["type"] == "blank":
        blocks.pop()
    return blocks


def tokenize_inline_markdown(text: str) -> list[tuple[str, str, str | None]]:
    """Tokenize inline Markdown spans into (kind, content, extra) tuples."""
    prepared = replace_br_tags(normalize_markdown_text(text))
    tokens: list[tuple[str, str, str | None]] = []
    pos = 0

    for match in _INLINE_RE.finditer(prepared):
        if match.start() > pos:
            tokens.append(("text", prepared[pos : match.start()], None))

        raw = match.group(0)
        if raw.startswith("``") and raw.endswith("``"):
            tokens.append(("code", raw[2:-2].strip(), None))
        elif raw.startswith("`") and raw.endswith("`"):
            tokens.append(("code", raw[1:-1], None))
        elif raw.startswith("[") and "](" in raw and raw.endswith(")"):
            inner = raw[1:-1]
            split_idx = inner.rfind("](")
            label = inner[:split_idx]
            url_part = inner[split_idx + 2 :].split()[0]
            tokens.append(("link", label, url_part))
        elif raw.startswith("http://") or raw.startswith("https://"):
            tokens.append(("link", raw, raw))
        elif (raw.startswith("***") and raw.endswith("***")) or (
            raw.startswith("___") and raw.endswith("___")
        ):
            tokens.append(("bold_italic", raw[3:-3], None))
        elif (raw.startswith("**") and raw.endswith("**")) or (
            raw.startswith("__") and raw.endswith("__")
        ):
            tokens.append(("bold", raw[2:-2], None))
        elif raw.startswith("~~") and raw.endswith("~~"):
            tokens.append(("strike", raw[2:-2], None))
        elif (raw.startswith("*") and raw.endswith("*")) or (
            raw.startswith("_") and raw.endswith("_")
        ):
            tokens.append(("italic", raw[1:-1], None))
        else:
            tokens.append(("text", raw, None))
        pos = match.end()

    if pos < len(prepared):
        tokens.append(("text", prepared[pos:], None))
    return tokens


def configure_markdown_tags(
    widget: tk.Text, base_font_size: int = 11, compact: bool = False
) -> None:
    """Configure rich Markdown tags on a Tkinter Text widget."""
    widget.tag_configure("md_bold", font=("Segoe UI Semibold", base_font_size))
    widget.tag_configure("md_italic", font=("Segoe UI Italic", base_font_size))
    widget.tag_configure(
        "md_bold_italic", font=("Segoe UI Semibold Italic", base_font_size)
    )
    widget.tag_configure(
        "md_strike",
        font=("Segoe UI", base_font_size, "overstrike"),
        foreground=MUTED,
    )
    widget.tag_configure(
        "code_inline",
        font=("Consolas", max(9, base_font_size - 1)),
        background=CODE_BG,
        foreground="#d2cbff",
    )
    widget.tag_configure(
        "md_link",
        foreground=LINK_COLOR,
        underline=True,
    )

    if compact:
        return

    widget.tag_configure(
        "md_h1",
        font=("Segoe UI Semibold", 16),
        foreground=TEXT,
        spacing1=12,
        spacing3=4,
    )
    widget.tag_configure(
        "md_h2",
        font=("Segoe UI Semibold", 14),
        foreground=TEXT,
        spacing1=10,
        spacing3=3,
    )
    widget.tag_configure(
        "md_h3",
        font=("Segoe UI Semibold", 12),
        foreground=TEXT,
        spacing1=8,
        spacing3=2,
    )
    widget.tag_configure(
        "md_h4",
        font=("Segoe UI Semibold", 11),
        foreground=TEXT_SECONDARY,
        spacing1=6,
        spacing3=2,
    )
    for h_tag in ("md_h1", "md_h2", "md_h3", "md_h4"):
        widget.tag_raise(h_tag, "md_bold")
    widget.tag_configure(
        "md_embed",
        lmargin1=18,
        lmargin2=18,
        spacing1=4,
        spacing3=6,
    )
    widget.tag_configure("md_bullet", foreground=ACCENT, font=("Segoe UI Semibold", 11))
    widget.tag_configure(
        "md_blockquote",
        foreground=TEXT_SECONDARY,
        background="#161924",
        font=("Segoe UI Italic", 10),
        lmargin1=30,
        lmargin2=30,
        rmargin=70,
        spacing1=4,
        spacing3=4,
    )
    for level in range(4):
        left = 22 + level * 18
        widget.tag_configure(
            f"md_list_{level}",
            lmargin1=left,
            lmargin2=left + 20,
            rmargin=40,
            spacing1=2,
            spacing3=3,
        )


def _insert_inline_tokens(
    widget: tk.Text,
    text: str,
    base_tags: tuple[str, ...],
    link_counter: list[int],
    on_open_url: Callable[[str], None],
) -> None:
    for kind, value, extra in tokenize_inline_markdown(text):
        if kind == "text":
            widget.insert(tk.END, value, base_tags)
        elif kind == "code":
            widget.insert(tk.END, value, base_tags + ("code_inline",))
        elif kind == "bold_italic":
            widget.insert(tk.END, value, base_tags + ("md_bold_italic",))
        elif kind == "bold":
            widget.insert(tk.END, value, base_tags + ("md_bold",))
        elif kind == "italic":
            widget.insert(tk.END, value, base_tags + ("md_italic",))
        elif kind == "strike":
            widget.insert(tk.END, value, base_tags + ("md_strike",))
        elif kind == "link" and extra:
            link_counter[0] += 1
            tag_name = f"md_link_target_{link_counter[0]}"
            widget.tag_configure(tag_name, foreground=LINK_COLOR, underline=True)
            widget.tag_bind(
                tag_name, "<Button-1>", lambda _e, url=extra: on_open_url(url)
            )
            widget.tag_bind(
                tag_name,
                "<Enter>",
                lambda _e: widget.configure(cursor="hand2"),
            )
            widget.tag_bind(
                tag_name,
                "<Leave>",
                lambda _e: widget.configure(cursor="arrow"),
            )
            widget.insert(tk.END, value, base_tags + ("md_link", tag_name))


class CodeBlockCard(tk.Frame):
    """Styled fenced code block card with language badge and Copy button."""

    def __init__(
        self,
        master: tk.Widget,
        lang: str,
        code: str,
        width: int,
        on_mousewheel: Callable[[object], None],
    ):
        super().__init__(
            master,
            bg=CODE_BG,
            highlightthickness=1,
            highlightbackground=BORDER,
            width=width,
        )
        self.code = code
        self._copy_reset_id: str | None = None

        header = tk.Frame(self, bg=PANEL_ELEVATED)
        header.pack(fill="x")

        lang_label = tk.Label(
            header,
            text=(lang or "code").lower(),
            fg=MUTED,
            bg=PANEL_ELEVATED,
            font=("Segoe UI Semibold", 8),
            padx=12,
            pady=5,
        )
        lang_label.pack(side="left")

        self.copy_btn = tk.Button(
            header,
            text="Copy",
            command=self._copy_code,
            bg=PANEL_ELEVATED,
            fg=TEXT_SECONDARY,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            font=("Segoe UI", 8),
            padx=10,
            pady=4,
            cursor="hand2",
        )
        self.copy_btn.pack(side="right", padx=4)

        approx_chars = max(24, (width - 28) // 8)
        self.code_text = tk.Text(
            self,
            bg=CODE_BG,
            fg="#d8dee9",
            font=("Consolas", 10),
            wrap="word",
            width=approx_chars,
            padx=12,
            pady=10,
            borderwidth=0,
            highlightthickness=0,
            cursor="arrow",
            height=max(1, len(code.splitlines()) or 1),
        )
        self.code_text.insert("1.0", code)
        self.code_text.configure(state="disabled")
        self.code_text.pack(fill="x", expand=True)
        self.code_text.bind("<Configure>", self._sync_height)

        for child in (self, header, lang_label, self.code_text):
            child.bind("<MouseWheel>", on_mousewheel)

    def _sync_height(self, event=None) -> None:
        if event is not None and event.width <= 20:
            return
        dl = self.code_text.count("1.0", "end-1c", "displaylines")
        if dl:
            self.code_text.configure(height=max(1, int(dl[0])))

    def set_width(self, width: int) -> None:
        self.configure(width=width)
        self.code_text.configure(width=max(24, (width - 28) // 8))
        self.after_idle(self._sync_height)

    def _copy_code(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.code)
        self.copy_btn.configure(text="Copied!", fg=GREEN)
        if self._copy_reset_id:
            try:
                self.after_cancel(self._copy_reset_id)
            except tk.TclError:
                pass
        self._copy_reset_id = self.after(
            1500, lambda: self.copy_btn.configure(text="Copy", fg=TEXT_SECONDARY)
        )


class MarkdownTable(tk.Frame):
    """Responsive bordered table widget rendered inside a Tkinter Text chat view."""

    def __init__(
        self,
        master: tk.Widget,
        headers: list[str],
        alignments: list[str],
        rows: list[list[str]],
        width: int,
        on_mousewheel: Callable[[object], None],
        on_open_url: Callable[[str], None],
    ):
        super().__init__(master, bg=BORDER, padx=1, pady=1)
        self.headers = headers
        self.alignments = alignments
        self.rows = rows
        self._on_mousewheel = on_mousewheel
        self._on_open_url = on_open_url
        self._cell_widgets: list[tuple[tk.Text, int]] = []
        self._link_counter = [0]

        self._measure_font = tkfont.Font(family="Segoe UI", size=10)
        self._desired_col_widths = self._compute_desired_column_widths()
        self._build_grid(width)

    def _compute_desired_column_widths(self) -> list[int]:
        col_count = len(self.headers)
        widths = [72] * col_count
        all_rows = [self.headers] + self.rows
        for row in all_rows:
            for idx in range(col_count):
                plain = strip_inline_markers(row[idx] if idx < len(row) else "")
                for line in plain.split("\n"):
                    measured = self._measure_font.measure(line) + 26
                    if measured > widths[idx]:
                        widths[idx] = measured
        return widths

    def _allocate_column_widths(self, total_width: int) -> list[int]:
        col_count = len(self.headers)
        usable = max(320, total_width - (col_count + 1))
        desired = list(self._desired_col_widths)
        total_desired = sum(desired)

        if total_desired <= usable:
            extra = usable - total_desired
            weights = [max(1, w) for w in desired]
            weight_sum = sum(weights)
            return [w + int(extra * weights[i] / weight_sum) for i, w in enumerate(desired)]

        # Keep short columns compact so wide narrative columns keep most of the width
        min_col = 56
        allocated = [0] * col_count
        remaining_cols = list(range(col_count))
        remaining_width = usable

        while remaining_cols:
            share = remaining_width / len(remaining_cols)
            small = [i for i in remaining_cols if desired[i] <= share]
            if not small:
                break
            for i in small:
                allocated[i] = max(min_col, desired[i])
                remaining_width -= allocated[i]
                remaining_cols.remove(i)

        if remaining_cols:
            rem_desired = sum(desired[i] for i in remaining_cols) or 1
            for i in remaining_cols:
                allocated[i] = max(
                    min_col, int(remaining_width * desired[i] / rem_desired)
                )
        return allocated

    def _build_grid(self, width: int) -> None:
        col_widths = self._allocate_column_widths(width)
        for col_idx, col_w in enumerate(col_widths):
            self.grid_columnconfigure(col_idx, minsize=col_w)

        self._add_row(0, self.headers, is_header=True, bg=PANEL_ELEVATED, col_widths=col_widths)
        for r_idx, row in enumerate(self.rows, start=1):
            row_bg = PANEL if r_idx % 2 == 1 else PANEL_ALT
            self._add_row(r_idx, row, is_header=False, bg=row_bg, col_widths=col_widths)

        self.bind("<MouseWheel>", self._on_mousewheel)

    def _add_row(
        self,
        row_idx: int,
        cells: list[str],
        is_header: bool,
        bg: str,
        col_widths: list[int],
    ) -> None:
        for col_idx, raw_value in enumerate(cells):
            align = self.alignments[col_idx] if col_idx < len(self.alignments) else "left"
            col_w = col_widths[col_idx]
            cell_box = tk.Frame(self, bg=bg)
            cell_box.grid(
                row=row_idx,
                column=col_idx,
                sticky="nsew",
                padx=(0, 1) if col_idx < len(cells) - 1 else (0, 0),
                pady=(0, 1),
            )
            cell_box.bind("<MouseWheel>", self._on_mousewheel)

            approx_chars = max(8, (col_w - 18) // 7)
            cell = tk.Text(
                cell_box,
                bg=bg,
                fg=TEXT if is_header else TEXT_SECONDARY,
                font=("Segoe UI Semibold" if is_header else "Segoe UI", 10),
                wrap="word",
                width=approx_chars,
                height=1,
                padx=9,
                pady=6,
                borderwidth=0,
                highlightthickness=0,
                cursor="arrow",
                spacing1=1,
                spacing3=2,
            )
            configure_markdown_tags(cell, base_font_size=10, compact=True)
            cell.tag_configure("cell_base", justify=align)
            if is_header:
                cell.tag_configure("cell_base", font=("Segoe UI Semibold", 10))
            _insert_inline_tokens(
                cell,
                raw_value,
                ("cell_base",),
                self._link_counter,
                self._on_open_url,
            )
            cell.configure(state="disabled")
            cell.pack(fill="both", expand=True)
            cell.bind("<MouseWheel>", self._on_mousewheel)
            cell.bind("<Configure>", lambda e, w=cell: self._sync_cell_height(w, e.width))
            self._cell_widgets.append((cell, col_idx))

    @staticmethod
    def _sync_cell_height(cell: tk.Text, width: int) -> None:
        if width <= 20:
            return
        dl = cell.count("1.0", "end-1c", "displaylines")
        if dl:
            cell.configure(height=max(1, int(dl[0])))

    def set_width(self, width: int) -> None:
        col_widths = self._allocate_column_widths(width)
        for col_idx, col_w in enumerate(col_widths):
            self.grid_columnconfigure(col_idx, minsize=col_w)
        for cell, col_idx in self._cell_widgets:
            approx_chars = max(8, (col_widths[col_idx] - 18) // 7)
            cell.configure(width=approx_chars)
            self.after_idle(lambda w=cell: self._sync_cell_height(w, w.winfo_width()))


class MarkdownTextRenderer:
    """Renders full Markdown (tables, code blocks, lists, headings, links) into tk.Text."""

    def __init__(self, widget: tk.Text):
        self.widget = widget
        self._embedded_widgets: list[tuple[tk.Widget, str]] = []
        self._link_counter = [0]
        self._resize_after_id: str | None = None
        configure_markdown_tags(self.widget, base_font_size=11, compact=False)
        self.widget.bind("<Configure>", self._on_container_configure, add="+")

    def clear_tracked_widgets(self) -> None:
        self._embedded_widgets.clear()

    def _get_available_width(self) -> int:
        actual = self.widget.winfo_width()
        if actual and actual > 180:
            return max(360, actual - 96)
        return 740

    def _on_container_configure(self, _event=None) -> None:
        if not self._embedded_widgets:
            return
        if self._resize_after_id:
            try:
                self.widget.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.widget.after(60, self._reflow_embedded_widgets)

    def _reflow_embedded_widgets(self) -> None:
        self._resize_after_id = None
        width = self._get_available_width()
        alive: list[tuple[tk.Widget, str]] = []
        for child, kind in self._embedded_widgets:
            if not child.winfo_exists():
                continue
            alive.append((child, kind))
            if kind in ("table", "code"):
                child.set_width(width)  # type: ignore[attr-defined]
            elif kind == "hr":
                child.configure(width=width)
        self._embedded_widgets = alive

    def _forward_mousewheel(self, event) -> str:
        delta = getattr(event, "delta", 0)
        if delta:
            self.widget.yview_scroll(int(-1 * (delta / 120)), "units")
        return "break"

    @staticmethod
    def _open_url(url: str) -> None:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    def render(self, content: str, base_tag: str = "agent_text") -> None:
        blocks = parse_markdown_blocks(content)
        if not blocks:
            return

        avail_width = self._get_available_width()

        for idx, block in enumerate(blocks):
            btype = block["type"]
            if btype == "blank":
                self.widget.insert(tk.END, "\n", base_tag)
                continue

            if btype == "code":
                card = CodeBlockCard(
                    self.widget,
                    lang=block["lang"],
                    code=block["code"],
                    width=avail_width,
                    on_mousewheel=self._forward_mousewheel,
                )
                self.widget.window_create(tk.END, window=card, pady=6)
                self.widget.insert(tk.END, "\n", (base_tag, "md_embed"))
                self._embedded_widgets.append((card, "code"))
                continue

            if btype == "table":
                table = MarkdownTable(
                    self.widget,
                    headers=block["headers"],
                    alignments=block["alignments"],
                    rows=block["rows"],
                    width=avail_width,
                    on_mousewheel=self._forward_mousewheel,
                    on_open_url=self._open_url,
                )
                self.widget.window_create(tk.END, window=table, pady=6)
                self.widget.insert(tk.END, "\n", (base_tag, "md_embed"))
                self._embedded_widgets.append((table, "table"))
                continue

            if btype == "hr":
                divider = tk.Frame(self.widget, bg=BORDER, height=1, width=avail_width)
                self.widget.window_create(tk.END, window=divider, pady=8)
                self.widget.insert(tk.END, "\n", (base_tag, "md_embed"))
                self._embedded_widgets.append((divider, "hr"))
                continue

            if btype == "heading":
                h_tag = f"md_h{min(4, max(1, block['level']))}"
                _insert_inline_tokens(
                    self.widget,
                    block["text"],
                    (base_tag, h_tag),
                    self._link_counter,
                    self._open_url,
                )
            elif btype == "blockquote":
                quote_text = "\n".join(block["lines"])
                _insert_inline_tokens(
                    self.widget,
                    quote_text,
                    (base_tag, "md_blockquote"),
                    self._link_counter,
                    self._open_url,
                )
            elif btype == "list_item":
                level = min(3, block["indent"])
                list_tag = f"md_list_{level}"
                self.widget.insert(
                    tk.END, block["marker"], (base_tag, list_tag, "md_bullet")
                )
                _insert_inline_tokens(
                    self.widget,
                    block["text"],
                    (base_tag, list_tag),
                    self._link_counter,
                    self._open_url,
                )
            elif btype == "paragraph":
                _insert_inline_tokens(
                    self.widget,
                    block["text"],
                    (base_tag,),
                    self._link_counter,
                    self._open_url,
                )

            if idx < len(blocks) - 1:
                self.widget.insert(tk.END, "\n", base_tag)

        current = self.widget.get("1.0", "end-1c")
        if not current.endswith("\n"):
            self.widget.insert(tk.END, "\n", base_tag)
