import tkinter as tk
from typing import Callable


BACKGROUND = "#0f1117"
SIDEBAR = "#151821"
PANEL = "#1b1f2a"
PANEL_ALT = "#171b25"
PANEL_ELEVATED = "#222736"
PANEL_HOVER = "#272d3d"
BORDER = "#2a3040"
TEXT = "#f3f4f6"
TEXT_SECONDARY = "#c4c9d4"
MUTED = "#8790a2"
ACCENT = "#8b7cff"
ACCENT_HOVER = "#7867f0"
ACCENT_SOFT = "#252242"
GREEN = "#62d69b"
DANGER = "#f07178"
DANGER_SOFT = "#331e24"

MEMORY_CATEGORIES = ("profile", "preference", "project", "constraint")

CATEGORY_STYLES: dict[str, tuple[str, str]] = {
    "profile": ("#60a5fa", "#1a2940"),
    "preference": ("#b7aaff", "#262244"),
    "project": ("#62d69b", "#182e26"),
    "constraint": ("#f4b860", "#332818"),
}


def format_importance_stars(importance: int) -> str:
    clamped = max(1, min(5, int(importance or 3)))
    return "★" * clamped + "☆" * (5 - clamped)


class MemoryEditorFrame(tk.Frame):
    """Inline form inside MemoryPanel for creating or editing a memory."""

    def __init__(
        self,
        master: tk.Widget,
        on_save: Callable[[str | None, str, str, int], None],
        on_cancel: Callable[[], None],
    ):
        super().__init__(
            master,
            bg=PANEL_ELEVATED,
            highlightthickness=1,
            highlightbackground=ACCENT,
        )
        self._on_save = on_save
        self._on_cancel = on_cancel
        self._editing_id: str | None = None
        self._category = "preference"
        self._importance = 3
        self._cat_buttons: dict[str, tk.Button] = {}
        self._star_buttons: list[tk.Button] = []

        header = tk.Frame(self, bg=PANEL_ELEVATED)
        header.pack(fill="x", padx=12, pady=(10, 6))
        self.mode_label = tk.Label(
            header,
            text="Add Long-Term Memory",
            fg=TEXT,
            bg=PANEL_ELEVATED,
            font=("Segoe UI Semibold", 10),
        )
        self.mode_label.pack(side="left")

        cat_row = tk.Frame(self, bg=PANEL_ELEVATED)
        cat_row.pack(fill="x", padx=12, pady=(2, 8))
        for cat in MEMORY_CATEGORIES:
            btn = tk.Button(
                cat_row,
                text=cat.capitalize(),
                command=lambda value=cat: self._set_category(value),
                relief="flat",
                borderwidth=0,
                padx=8,
                pady=4,
                font=("Segoe UI", 8),
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 5))
            self._cat_buttons[cat] = btn

        imp_row = tk.Frame(self, bg=PANEL_ELEVATED)
        imp_row.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(
            imp_row,
            text="Importance:",
            fg=MUTED,
            bg=PANEL_ELEVATED,
            font=("Segoe UI", 8),
        ).pack(side="left", padx=(0, 6))
        for level in range(1, 6):
            star_btn = tk.Button(
                imp_row,
                text="★",
                command=lambda lvl=level: self._set_importance(lvl),
                bg=PANEL_ELEVATED,
                activebackground=PANEL_ELEVATED,
                relief="flat",
                borderwidth=0,
                font=("Segoe UI", 11),
                padx=2,
                cursor="hand2",
            )
            star_btn.pack(side="left")
            self._star_buttons.append(star_btn)

        self.content_input = tk.Text(
            self,
            height=3,
            bg=PANEL,
            fg=TEXT,
            insertbackground=TEXT,
            font=("Segoe UI", 9),
            wrap="word",
            padx=8,
            pady=6,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.content_input.pack(fill="x", padx=12, pady=(0, 8))

        actions = tk.Frame(self, bg=PANEL_ELEVATED)
        actions.pack(fill="x", padx=12, pady=(0, 10))
        tk.Button(
            actions,
            text="Cancel",
            command=self._on_cancel,
            bg=PANEL,
            fg=TEXT_SECONDARY,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=5,
            font=("Segoe UI", 8),
            cursor="hand2",
        ).pack(side="right")
        self.save_btn = tk.Button(
            actions,
            text="Save Memory",
            command=self._submit,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_HOVER,
            activeforeground="white",
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=5,
            font=("Segoe UI Semibold", 8),
            cursor="hand2",
        )
        self.save_btn.pack(side="right", padx=(0, 6))

        self._set_category("preference")
        self._set_importance(3)

    def open_for_create(self, default_category: str = "preference") -> None:
        self._editing_id = None
        self.mode_label.configure(text="Add Long-Term Memory")
        self.save_btn.configure(text="Save Memory")
        self._set_category(
            default_category if default_category in MEMORY_CATEGORIES else "preference"
        )
        self._set_importance(3)
        self.content_input.delete("1.0", tk.END)
        self.content_input.focus_set()

    def open_for_edit(self, memory: dict) -> None:
        self._editing_id = memory["id"]
        self.mode_label.configure(text="Edit Memory")
        self.save_btn.configure(text="Update")
        self._set_category(memory.get("category", "preference"))
        self._set_importance(int(memory.get("importance", 3)))
        self.content_input.delete("1.0", tk.END)
        self.content_input.insert("1.0", memory.get("content", ""))
        self.content_input.focus_set()

    def _set_category(self, category: str) -> None:
        self._category = category
        for cat, btn in self._cat_buttons.items():
            fg, soft_bg = CATEGORY_STYLES[cat]
            if cat == category:
                btn.configure(bg=soft_bg, fg=fg, font=("Segoe UI Semibold", 8))
            else:
                btn.configure(bg=PANEL, fg=MUTED, font=("Segoe UI", 8))

    def _set_importance(self, importance: int) -> None:
        self._importance = importance
        for idx, btn in enumerate(self._star_buttons, start=1):
            btn.configure(fg="#f4b860" if idx <= importance else "#4b5263")

    def _submit(self) -> None:
        content = self.content_input.get("1.0", "end-1c").strip()
        if not content:
            return
        self._on_save(self._editing_id, self._category, content, self._importance)


class MemoryCard(tk.Frame):
    """Card displaying a single long-term memory with edit/delete actions."""

    def __init__(
        self,
        master: tk.Widget,
        memory: dict,
        relative_time: str,
        on_edit: Callable[[dict], None],
        on_delete: Callable[[dict], None],
    ):
        super().__init__(
            master,
            bg=PANEL,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.memory = memory
        category = memory.get("category", "profile")
        fg, badge_bg = CATEGORY_STYLES.get(category, (ACCENT, ACCENT_SOFT))

        top = tk.Frame(self, bg=PANEL)
        top.pack(fill="x", padx=10, pady=(8, 4))

        tk.Label(
            top,
            text=category.upper(),
            fg=fg,
            bg=badge_bg,
            font=("Segoe UI Semibold", 7),
            padx=6,
            pady=2,
        ).pack(side="left")

        stars = format_importance_stars(int(memory.get("importance", 3)))
        tk.Label(
            top,
            text=f"  {stars}",
            fg="#f4b860",
            bg=PANEL,
            font=("Segoe UI", 8),
        ).pack(side="left")

        del_btn = tk.Label(
            top,
            text="✕",
            fg=MUTED,
            bg=PANEL,
            font=("Segoe UI", 8),
            padx=5,
            cursor="hand2",
        )
        del_btn.pack(side="right")
        del_btn.bind("<Button-1>", lambda _e: on_delete(memory))
        del_btn.bind("<Enter>", lambda _e: del_btn.configure(fg=DANGER))
        del_btn.bind("<Leave>", lambda _e: del_btn.configure(fg=MUTED))

        edit_btn = tk.Label(
            top,
            text="Edit",
            fg=MUTED,
            bg=PANEL,
            font=("Segoe UI", 8),
            padx=6,
            cursor="hand2",
        )
        edit_btn.pack(side="right")
        edit_btn.bind("<Button-1>", lambda _e: on_edit(memory))
        edit_btn.bind("<Enter>", lambda _e: edit_btn.configure(fg=TEXT))
        edit_btn.bind("<Leave>", lambda _e: edit_btn.configure(fg=MUTED))

        body = tk.Label(
            self,
            text=memory.get("content", ""),
            fg=TEXT_SECONDARY,
            bg=PANEL,
            font=("Segoe UI", 9),
            justify="left",
            anchor="w",
            wraplength=284,
        )
        body.pack(fill="x", padx=10, pady=(2, 6))

        if relative_time:
            tk.Label(
                self,
                text=f"Updated {relative_time}",
                fg=MUTED,
                bg=PANEL,
                font=("Segoe UI", 7),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(0, 8))


class MemoryPanel(tk.Frame):
    """Right-hand drawer displaying and managing long-term user memories."""

    def __init__(
        self,
        master: tk.Widget,
        format_time_fn: Callable[[str | None], str],
        on_close: Callable[[], None],
        on_refresh: Callable[[], None],
        on_save_memory: Callable[[str | None, str, str, int], None],
        on_delete_memory: Callable[[dict], None],
    ):
        super().__init__(master, bg=SIDEBAR, width=340)
        self.pack_propagate(False)
        self._format_time = format_time_fn
        self._on_close = on_close
        self._on_refresh = on_refresh
        self._on_save_memory = on_save_memory
        self._on_delete_memory = on_delete_memory

        self._memories: list[dict] = []
        self._active_filter = "all"
        self._filter_buttons: dict[str, tk.Button] = {}
        self._editor_visible = False

        self._build_ui()

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=SIDEBAR, height=64)
        header.pack(fill="x", padx=16)
        header.pack_propagate(False)

        title_box = tk.Frame(header, bg=SIDEBAR)
        title_box.pack(side="left", pady=12, fill="x", expand=True)
        tk.Label(
            title_box,
            text="Long-Term Memory",
            fg=TEXT,
            bg=SIDEBAR,
            font=("Segoe UI Semibold", 11),
            anchor="w",
        ).pack(fill="x")
        self.subtitle_label = tk.Label(
            title_box,
            text="Remembered across conversations",
            fg=MUTED,
            bg=SIDEBAR,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.subtitle_label.pack(fill="x")

        btn_box = tk.Frame(header, bg=SIDEBAR)
        btn_box.pack(side="right", pady=18)

        tk.Button(
            btn_box,
            text="+ Add",
            command=self._open_add_editor,
            bg=ACCENT_SOFT,
            fg="#c8c4ff",
            activebackground=ACCENT,
            activeforeground="white",
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=4,
            font=("Segoe UI Semibold", 8),
            cursor="hand2",
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            btn_box,
            text="↻",
            command=self._on_refresh,
            bg=PANEL,
            fg=TEXT_SECONDARY,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            padx=7,
            pady=3,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            btn_box,
            text="✕",
            command=self._on_close,
            bg=SIDEBAR,
            fg=MUTED,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            padx=6,
            pady=3,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side="left")

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        filter_bar = tk.Frame(self, bg=SIDEBAR)
        filter_bar.pack(fill="x", padx=12, pady=(10, 8))
        for key, label in (
            ("all", "All"),
            ("profile", "Profile"),
            ("preference", "Prefs"),
            ("project", "Projects"),
            ("constraint", "Rules"),
        ):
            btn = tk.Button(
                filter_bar,
                text=label,
                command=lambda k=key: self._set_filter(k),
                relief="flat",
                borderwidth=0,
                padx=8,
                pady=4,
                font=("Segoe UI", 8),
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 4))
            self._filter_buttons[key] = btn
        self._update_filter_styles()

        self.editor = MemoryEditorFrame(
            self,
            on_save=self._handle_editor_save,
            on_cancel=self.hide_editor,
        )

        self.list_container = tk.Frame(self, bg=SIDEBAR)
        self.list_container.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.canvas = tk.Canvas(
            self.list_container,
            bg=SIDEBAR,
            highlightthickness=0,
            borderwidth=0,
        )
        self.scrollbar = tk.Scrollbar(
            self.list_container,
            orient="vertical",
            command=self.canvas.yview,
            bg=SIDEBAR,
            troughcolor=SIDEBAR,
            activebackground=PANEL_HOVER,
            borderwidth=0,
            highlightthickness=0,
            width=8,
        )
        self.cards_frame = tk.Frame(self.canvas, bg=SIDEBAR)
        self.cards_frame.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._window_id = self.canvas.create_window(
            (0, 0), window=self.cards_frame, anchor="nw"
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._window_id, width=e.width),
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")

    def _on_wheel(self, event) -> None:
        widget = self.winfo_toplevel().winfo_containing(event.x_root, event.y_root)
        if widget is None or not str(widget).startswith(str(self.canvas)):
            return
        if self.canvas.winfo_height() < self.cards_frame.winfo_reqheight():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def set_memories(self, memories: list[dict]) -> None:
        self._memories = list(memories)
        count = len(self._memories)
        noun = "memory" if count == 1 else "memories"
        self.subtitle_label.configure(text=f"{count} {noun} active across chats")
        self._render_cards()

    def _set_filter(self, key: str) -> None:
        self._active_filter = key
        self._update_filter_styles()
        self._render_cards()

    def _update_filter_styles(self) -> None:
        for key, btn in self._filter_buttons.items():
            if key == self._active_filter:
                btn.configure(bg=PANEL_ELEVATED, fg=TEXT, font=("Segoe UI Semibold", 8))
            else:
                btn.configure(bg=SIDEBAR, fg=MUTED, font=("Segoe UI", 8))

    def _open_add_editor(self) -> None:
        default_cat = (
            self._active_filter
            if self._active_filter in MEMORY_CATEGORIES
            else "preference"
        )
        self.editor.open_for_create(default_cat)
        if not self._editor_visible:
            self.editor.pack(
                fill="x", padx=12, pady=(0, 10), before=self.list_container
            )
            self._editor_visible = True

    def _open_edit_editor(self, memory: dict) -> None:
        self.editor.open_for_edit(memory)
        if not self._editor_visible:
            self.editor.pack(
                fill="x", padx=12, pady=(0, 10), before=self.list_container
            )
            self._editor_visible = True

    def hide_editor(self) -> None:
        if self._editor_visible:
            self.editor.pack_forget()
            self._editor_visible = False

    def _handle_editor_save(
        self, memory_id: str | None, category: str, content: str, importance: int
    ) -> None:
        self.hide_editor()
        self._on_save_memory(memory_id, category, content, importance)

    def _render_cards(self) -> None:
        for child in self.cards_frame.winfo_children():
            child.destroy()

        filtered = [
            m
            for m in self._memories
            if self._active_filter == "all" or m.get("category") == self._active_filter
        ]

        if not filtered:
            msg = (
                "No memories in this category."
                if self._memories
                else "No long-term memories yet.\n\nShare your preferences, projects, or rules in chat—or click + Add to save one directly."
            )
            tk.Label(
                self.cards_frame,
                text=msg,
                fg=MUTED,
                bg=SIDEBAR,
                font=("Segoe UI", 9),
                wraplength=280,
                justify="center",
                pady=32,
            ).pack(fill="x", padx=12)
            return

        for mem in filtered:
            rel = self._format_time(mem.get("updated_at"))
            card = MemoryCard(
                self.cards_frame,
                memory=mem,
                relative_time=rel,
                on_edit=self._open_edit_editor,
                on_delete=self._on_delete_memory,
            )
            card.pack(fill="x", padx=4, pady=(0, 8))

