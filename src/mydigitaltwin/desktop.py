import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import re
import socket
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

import uvicorn

from mydigitaltwin.markdown_renderer import MarkdownTextRenderer
from mydigitaltwin.memory_panel import MemoryPanel


USER_ID = "desktop"

BACKGROUND = "#0f1117"
SIDEBAR = "#151821"
PANEL = "#1b1f2a"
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
WARNING = "#f4b860"
DANGER = "#f07178"
DANGER_SOFT = "#331e24"
CODE_BG = "#141720"
USER_BG = "#23203d"

INPUT_PLACEHOLDER = "Message Agent Twin..."
SEARCH_PLACEHOLDER = "Search conversations..."


def _enable_dpi_awareness() -> None:
    """Enable sharp DPI scaling on Windows when available."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def parse_timestamp(ts: str | None) -> datetime | None:
    """Parse SQLite CURRENT_TIMESTAMP or ISO-8601 strings as local datetime."""
    if not ts:
        return None
    raw = ts.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
            return dt.astimezone()
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone()
    except ValueError:
        return None


def format_message_time(ts: str | None) -> str:
    """Format a message timestamp concisely for chat headers."""
    dt = parse_timestamp(ts)
    if not dt:
        return ""
    now = datetime.now().astimezone()
    if dt.date() == now.date():
        return dt.strftime("%H:%M")
    return dt.strftime("%b %d, %H:%M")


def format_relative_time(ts: str | None) -> str:
    """Format a conversation updated_at timestamp for the sidebar."""
    dt = parse_timestamp(ts)
    if not dt:
        return ""
    now = datetime.now().astimezone()
    delta = now - dt
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400 and dt.date() == now.date():
        return f"{seconds // 3600}h ago"
    if (now.date() - dt.date()).days == 1:
        return "Yesterday"
    return dt.strftime("%b %d")


def truncate_text(text: str, max_len: int) -> str:
    """Collapse newlines/spaces and truncate text cleanly."""
    collapsed = " ".join((text or "").split())
    if len(collapsed) <= max_len:
        return collapsed
    return collapsed[: max_len - 1].rstrip() + "…"


def parse_sse_line(raw_line: bytes) -> dict | None:
    """Decode one SSE line and return its JSON payload if present."""
    line = raw_line.decode("utf-8", errors="replace").strip()
    if not line.startswith("data: "):
        return None
    payload = line[6:].strip()
    if not payload:
        return None
    return json.loads(payload)


class ApiClient:
    """HTTP + SSE client for the updated MyDigitalTwin backend."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def request_json(
        self, path: str, method: str = "GET", data: dict | None = None, timeout: int = 30
    ) -> dict:
        payload = None if data is None else json.dumps(data).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Server returned {error.code}: {detail}") from error
        except URLError as error:
            raise RuntimeError(f"Could not reach the local app: {error.reason}") from error

    def list_conversations(self, user_id: str = USER_ID) -> list[dict]:
        data = self.request_json(f"/conversations/user/{user_id}")
        return data.get("conversations", [])

    def get_history(self, conversation_id: str) -> dict:
        return self.request_json(f"/conversations/{conversation_id}/history")

    def delete_conversation(self, conversation_id: str) -> dict:
        return self.request_json(f"/conversations/{conversation_id}", method="DELETE")

    def list_memories(self, user_id: str = USER_ID) -> list[dict]:
        data = self.request_json(f"/memories/user/{user_id}")
        return data.get("memories", [])

    def create_memory(
        self,
        category: str,
        content: str,
        importance: int = 3,
        user_id: str = USER_ID,
    ) -> dict:
        data = self.request_json(
            f"/memories/user/{user_id}",
            method="POST",
            data={
                "category": category,
                "content": content,
                "importance": importance,
            },
        )
        return data.get("memory", {})

    def update_memory(
        self,
        memory_id: str,
        category: str,
        content: str,
        importance: int,
        user_id: str = USER_ID,
    ) -> dict:
        return self.request_json(
            f"/memories/{memory_id}/user/{user_id}",
            method="PUT",
            data={
                "category": category,
                "content": content,
                "importance": importance,
            },
        )

    def delete_memory(self, memory_id: str, user_id: str = USER_ID) -> dict:
        return self.request_json(
            f"/memories/{memory_id}/user/{user_id}", method="DELETE"
        )

    def get_capabilities(self) -> dict:
        return self.request_json("/system/capabilities")

    def stream_chat(
        self,
        user_id: str,
        question: str,
        conversation_id: str | None,
        message_id: str,
        on_event: Callable[[dict], None],
    ) -> None:
        payload = json.dumps(
            {
                "user_id": user_id,
                "question": question,
                "conversation_id": conversation_id,
                "message_id": message_id,
            }
        ).encode("utf-8")
        request = Request(
            self.base_url + "/chat/stream",
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=180) as response:
                for raw_line in response:
                    event = parse_sse_line(raw_line)
                    if event is not None:
                        on_event(event)
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Server returned {error.code}: {detail}") from error
        except URLError as error:
            raise RuntimeError(f"Could not reach the local app: {error.reason}") from error


class ConversationRow(tk.Frame):
    """Interactive sidebar card representing a saved conversation."""

    def __init__(
        self,
        master: tk.Widget,
        conversation: dict,
        is_active: bool,
        on_select: Callable[[str], None],
        on_delete: Callable[[str, str], None],
    ):
        bg = PANEL_ELEVATED if is_active else SIDEBAR
        super().__init__(master, bg=bg, cursor="hand2")
        self.conv_id = conversation["id"]
        self.title_full = conversation.get("title") or "New Chat"
        self.is_active = is_active
        self._bg = bg
        self._on_select = on_select
        self._on_delete = on_delete

        self.indicator = tk.Frame(
            self,
            bg=ACCENT if is_active else bg,
            width=3,
        )
        self.indicator.pack(side="left", fill="y", pady=6)

        text_box = tk.Frame(self, bg=bg)
        text_box.pack(side="left", fill="both", expand=True, padx=(10, 4), pady=8)

        self.title_label = tk.Label(
            text_box,
            text=truncate_text(self.title_full, 28),
            fg=TEXT if is_active else TEXT_SECONDARY,
            bg=bg,
            font=("Segoe UI Semibold" if is_active else "Segoe UI", 10),
            anchor="w",
        )
        self.title_label.pack(fill="x")

        rel_time = format_relative_time(conversation.get("updated_at"))
        self.time_label = tk.Label(
            text_box,
            text=rel_time or "Active",
            fg=MUTED,
            bg=bg,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.time_label.pack(fill="x", pady=(1, 0))

        self.delete_btn = tk.Label(
            self,
            text="✕",
            fg=MUTED if is_active else bg,
            bg=bg,
            font=("Segoe UI", 9),
            padx=8,
            pady=4,
            cursor="hand2",
        )
        self.delete_btn.pack(side="right", padx=(0, 6))
        self.delete_btn.bind("<Button-1>", self._handle_delete)
        self.delete_btn.bind("<Enter>", lambda _e: self.delete_btn.configure(fg=DANGER))
        self.delete_btn.bind(
            "<Leave>",
            lambda _e: self.delete_btn.configure(fg=MUTED if self.is_active else self._bg),
        )

        self._interactive_widgets = [self, self.indicator, text_box, self.title_label, self.time_label]
        for widget in self._interactive_widgets:
            widget.bind("<Button-1>", self._handle_select)
            widget.bind("<Button-3>", self._show_context_menu)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

        self._menu = tk.Menu(
            self,
            tearoff=0,
            bg=PANEL,
            fg=TEXT,
            activebackground=DANGER_SOFT,
            activeforeground=DANGER,
            borderwidth=0,
        )
        self._menu.add_command(
            label="Delete conversation",
            command=lambda: self._on_delete(self.conv_id, self.title_full),
        )

    def _set_surface(self, color: str, show_delete: bool) -> None:
        self._bg = color
        for widget in self._interactive_widgets:
            if widget is self.indicator:
                widget.configure(bg=ACCENT if self.is_active else color)
            else:
                widget.configure(bg=color)
        self.delete_btn.configure(
            bg=color,
            fg=MUTED if (self.is_active or show_delete) else color,
        )

    def _on_enter(self, _event=None) -> None:
        if not self.is_active:
            self._set_surface(PANEL_HOVER, show_delete=True)
        else:
            self.delete_btn.configure(fg=TEXT_SECONDARY)

    def _on_leave(self, _event=None) -> None:
        # Avoid flicker when moving across child widgets inside the same row
        x, y = self.winfo_pointerxy()
        widget_under = self.winfo_containing(x, y)
        if widget_under is not None and (
            widget_under is self or str(widget_under).startswith(str(self) + ".")
        ):
            return
        target_bg = PANEL_ELEVATED if self.is_active else SIDEBAR
        self._set_surface(target_bg, show_delete=False)

    def _handle_select(self, _event=None) -> None:
        self._on_select(self.conv_id)

    def _handle_delete(self, _event=None) -> str:
        self._on_delete(self.conv_id, self.title_full)
        return "break"

    def _show_context_menu(self, event) -> None:
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()


class DesktopApp:
    def __init__(self, root: tk.Tk, base_url: str):
        self.root = root
        self.api = ApiClient(base_url)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()

        self.conversation_id: str | None = None
        self.conversation_title: str = "New conversation"
        self.conversations: list[dict] = []
        self.memories: list[dict] = []
        self._memory_panel_visible = False
        self._memory_snapshot: tuple[tuple[str, str, str, int], ...] = ()
        self._memory_highlight_after_id: str | None = None
        self._memory_request_seq = 0
        self.busy = False
        self.showing_welcome = False
        self.has_streamed_tokens = False
        self.streamed_chunks: list[str] = []
        self._history_request_seq = 0
        self._sending_new_conversation = False
        self._pending_title_conv_id: str | None = None
        self._pending_provisional_title: str | None = None
        self._title_poll_after_ids: list[str] = []
        self._search_var = tk.StringVar()
        self._search_has_focus = False
        self._input_has_placeholder = True

        self.root.title("MyDigitalTwin")
        self.root.geometry("1260x780")
        self.root.minsize(960, 620)
        self.root.configure(bg=BACKGROUND)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self._style()
        self._build_layout()
        self._bind_shortcuts()
        self._refresh_conversations(select_latest=True)
        self._refresh_memories(notify_on_change=False)
        self._refresh_capabilities()
        self._poll_events()

    def _style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Accent.TButton",
            font=("Segoe UI Semibold", 10),
            background=ACCENT,
            foreground="white",
            borderwidth=0,
            padding=(12, 9),
        )
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER)])

    def _build_layout(self) -> None:
        self._build_sidebar()
        self._build_main_area()
        self._build_memory_panel()

    def _build_sidebar(self) -> None:
        self.sidebar = tk.Frame(self.root, bg=SIDEBAR, width=280)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=18, pady=(20, 16))
        mark = tk.Label(
            brand,
            text="M",
            font=("Segoe UI", 13, "bold"),
            fg="white",
            bg=ACCENT,
            width=2,
            height=1,
            pady=4,
        )
        mark.pack(side="left")
        tk.Label(
            brand,
            text="MyDigitalTwin",
            font=("Segoe UI Semibold", 13),
            fg=TEXT,
            bg=SIDEBAR,
        ).pack(side="left", padx=10)

        self.new_chat_btn = tk.Button(
            self.sidebar,
            text="+   New conversation",
            command=self._start_new_conversation,
            bg=PANEL,
            fg=TEXT,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Segoe UI Semibold", 10),
            pady=9,
            cursor="hand2",
        )
        self.new_chat_btn.pack(fill="x", padx=16, pady=(0, 12))

        search_box = tk.Frame(
            self.sidebar,
            bg=PANEL,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        search_box.pack(fill="x", padx=16, pady=(0, 14))
        self.search_entry = tk.Entry(
            search_box,
            textvariable=self._search_var,
            bg=PANEL,
            fg=MUTED,
            insertbackground=TEXT,
            relief="flat",
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        self.search_entry.pack(side="left", fill="x", expand=True, padx=10, pady=7)
        self.search_entry.insert(0, SEARCH_PLACEHOLDER)
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self._search_var.trace_add("write", lambda *_args: self._render_conversation_list())

        self.clear_search_btn = tk.Label(
            search_box,
            text="✕",
            fg=MUTED,
            bg=PANEL,
            font=("Segoe UI", 8),
            padx=8,
            cursor="hand2",
        )
        self.clear_search_btn.bind("<Button-1>", lambda _e: self._clear_search())

        section_bar = tk.Frame(self.sidebar, bg=SIDEBAR)
        section_bar.pack(fill="x", padx=18, pady=(0, 6))
        tk.Label(
            section_bar,
            text="CONVERSATIONS",
            font=("Segoe UI", 8, "bold"),
            fg=MUTED,
            bg=SIDEBAR,
        ).pack(side="left")
        self.conv_count_label = tk.Label(
            section_bar,
            text="0",
            font=("Segoe UI", 8),
            fg=MUTED,
            bg=SIDEBAR,
        )
        self.conv_count_label.pack(side="right")

        list_container = tk.Frame(self.sidebar, bg=SIDEBAR)
        list_container.pack(fill="both", expand=True, padx=10)

        self.sidebar_canvas = tk.Canvas(
            list_container,
            bg=SIDEBAR,
            highlightthickness=0,
            borderwidth=0,
        )
        self.sidebar_scrollbar = tk.Scrollbar(
            list_container,
            orient="vertical",
            command=self.sidebar_canvas.yview,
            bg=SIDEBAR,
            troughcolor=SIDEBAR,
            activebackground=PANEL_HOVER,
            borderwidth=0,
            highlightthickness=0,
            width=8,
        )
        self.sidebar_list_frame = tk.Frame(self.sidebar_canvas, bg=SIDEBAR)
        self.sidebar_list_frame.bind(
            "<Configure>",
            lambda _e: self.sidebar_canvas.configure(
                scrollregion=self.sidebar_canvas.bbox("all")
            ),
        )
        self._sidebar_window_id = self.sidebar_canvas.create_window(
            (0, 0), window=self.sidebar_list_frame, anchor="nw"
        )
        self.sidebar_canvas.bind(
            "<Configure>",
            lambda e: self.sidebar_canvas.itemconfigure(
                self._sidebar_window_id, width=e.width
            ),
        )
        self.sidebar_canvas.configure(yscrollcommand=self.sidebar_scrollbar.set)
        self.sidebar_canvas.pack(side="left", fill="both", expand=True)
        self.sidebar_scrollbar.pack(side="right", fill="y")

        self.sidebar_canvas.bind_all("<MouseWheel>", self._on_sidebar_wheel)

        profile = tk.Frame(self.sidebar, bg=SIDEBAR)
        profile.pack(fill="x", padx=16, pady=14)
        tk.Frame(profile, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))

        cap_row = tk.Frame(profile, bg=SIDEBAR)
        cap_row.pack(fill="x", pady=(0, 6))
        self.gmail_status_label = tk.Label(
            cap_row,
            text="○  Gmail checking...",
            fg=MUTED,
            bg=SIDEBAR,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.gmail_status_label.pack(side="left")

        user_row = tk.Frame(profile, bg=SIDEBAR)
        user_row.pack(fill="x")
        tk.Label(
            user_row,
            text="●",
            fg=GREEN,
            bg=SIDEBAR,
            font=("Segoe UI", 10),
        ).pack(side="left")
        tk.Label(
            user_row,
            text=f"  {USER_ID}",
            fg=TEXT_SECONDARY,
            bg=SIDEBAR,
            font=("Segoe UI", 9),
        ).pack(side="left")
        self.sidebar_memory_label = tk.Label(
            user_row,
            text="0 memories",
            fg=ACCENT,
            bg=SIDEBAR,
            font=("Segoe UI Semibold", 8),
            cursor="hand2",
        )
        self.sidebar_memory_label.pack(side="right")
        self.sidebar_memory_label.bind("<Button-1>", lambda _e: self._toggle_memory_panel())

        tk.Frame(self.root, bg=BORDER, width=1).pack(side="left", fill="y")

    def _build_main_area(self) -> None:
        content = tk.Frame(self.root, bg=BACKGROUND)
        content.pack(side="left", fill="both", expand=True)

        header = tk.Frame(content, bg=BACKGROUND, height=64)
        header.pack(fill="x", padx=28)
        header.pack_propagate(False)

        title_block = tk.Frame(header, bg=BACKGROUND)
        title_block.pack(side="left", pady=12, fill="x", expand=True)
        self.header_title = tk.Label(
            title_block,
            text="New conversation",
            fg=TEXT,
            bg=BACKGROUND,
            font=("Segoe UI Semibold", 12),
            anchor="w",
        )
        self.header_title.pack(fill="x")
        self.header_subtitle = tk.Label(
            title_block,
            text="Agent Twin · Ready for a new topic",
            fg=MUTED,
            bg=BACKGROUND,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.header_subtitle.pack(fill="x")

        header_actions = tk.Frame(header, bg=BACKGROUND)
        header_actions.pack(side="right", pady=16)

        self.status = tk.Label(
            header_actions,
            text="●  Ready",
            fg=GREEN,
            bg=PANEL,
            font=("Segoe UI", 9),
            padx=12,
            pady=5,
        )
        self.status.pack(side="left", padx=(0, 8))

        self.memory_toggle_btn = tk.Button(
            header_actions,
            text="Memories (0)",
            command=self._toggle_memory_panel,
            bg=PANEL,
            fg=TEXT_SECONDARY,
            activebackground=PANEL_HOVER,
            activeforeground=TEXT,
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=5,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        self.memory_toggle_btn.pack(side="left", padx=(0, 8))

        self.delete_active_btn = tk.Button(
            header_actions,
            text="Delete",
            command=self._delete_active_conversation,
            bg=PANEL,
            fg=MUTED,
            activebackground=DANGER_SOFT,
            activeforeground=DANGER,
            disabledforeground="#525866",
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=5,
            font=("Segoe UI", 9),
            cursor="hand2",
            state="disabled",
        )
        self.delete_active_btn.pack(side="left")

        tk.Frame(content, bg=BORDER, height=1).pack(fill="x")

        chat_frame = tk.Frame(content, bg=BACKGROUND)
        self.conversation = tk.Text(
            chat_frame,
            bg=BACKGROUND,
            fg=TEXT,
            font=("Segoe UI", 11),
            wrap="word",
            padx=28,
            pady=20,
            borderwidth=0,
            highlightthickness=0,
            state="disabled",
            cursor="arrow",
            spacing1=3,
            spacing3=6,
            yscrollcommand=lambda first, last: scrollbar.set(first, last),
        )
        self.conversation.pack(side="left", fill="both", expand=True)
        scrollbar = tk.Scrollbar(
            chat_frame,
            orient="vertical",
            command=self.conversation.yview,
            bg=BACKGROUND,
            troughcolor=BACKGROUND,
            activebackground=PANEL_HOVER,
            borderwidth=0,
            highlightthickness=0,
            width=10,
        )
        scrollbar.pack(side="right", fill="y")
        self._configure_chat_tags()

        self.quick_prompts = tk.Frame(content, bg=BACKGROUND)
        self.quick_prompts.pack(side="bottom", fill="x", padx=32, pady=(0, 12))
        for prompt in (
            "Check my latest unread emails",
            "What do you remember about me?",
            "Help me plan my current project",
        ):
            button = tk.Button(
                self.quick_prompts,
                text=prompt,
                command=lambda value=prompt: self._send_text(value),
                bg=PANEL,
                fg="#c8c4ff",
                activebackground=PANEL_HOVER,
                activeforeground=TEXT,
                relief="flat",
                borderwidth=0,
                highlightthickness=1,
                highlightbackground=BORDER,
                padx=14,
                pady=8,
                font=("Segoe UI", 9),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 8))

        composer = tk.Frame(content, bg=BACKGROUND)
        composer.pack(side="bottom", fill="x", padx=28, pady=(0, 8))
        self.input_frame = tk.Frame(
            composer, bg=PANEL, highlightthickness=1, highlightbackground=BORDER
        )
        self.input_frame.pack(fill="x")
        self.input = tk.Text(
            self.input_frame,
            height=3,
            bg=PANEL,
            fg=MUTED,
            insertbackground=TEXT,
            font=("Segoe UI", 11),
            wrap="word",
            padx=14,
            pady=12,
            borderwidth=0,
            highlightthickness=0,
        )
        self.input.pack(side="left", fill="both", expand=True)
        self.input.insert("1.0", INPUT_PLACEHOLDER)
        self.input.bind("<FocusIn>", self._on_input_focus_in)
        self.input.bind("<FocusOut>", self._on_input_focus_out)
        self.input.bind("<Return>", self._send_from_event)
        self.input.bind("<Shift-Return>", self._insert_newline)

        self.send_button = tk.Button(
            self.input_frame,
            text="Send",
            command=self._send,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_HOVER,
            activeforeground="white",
            disabledforeground="#a7a0d8",
            relief="flat",
            borderwidth=0,
            padx=18,
            pady=9,
            font=("Segoe UI Semibold", 10),
            cursor="hand2",
        )
        self.send_button.pack(side="right", padx=10, pady=10, anchor="s")

        self.footer = tk.Label(
            content,
            text="Enter to send  ·  Shift+Enter new line  ·  Ctrl+N new chat  ·  Ctrl+M memories  ·  Ctrl+F search",
            fg="#6f7787",
            bg=BACKGROUND,
            font=("Segoe UI", 8),
        )
        self.footer.pack(side="bottom", pady=(0, 10))
        chat_frame.pack(side="top", fill="both", expand=True, padx=18)

    def _build_memory_panel(self) -> None:
        self.memory_divider = tk.Frame(self.root, bg=BORDER, width=1)
        self.memory_panel = MemoryPanel(
            self.root,
            format_time_fn=format_relative_time,
            on_close=self._toggle_memory_panel,
            on_refresh=lambda: self._refresh_memories(notify_on_change=False),
            on_save_memory=self._save_memory,
            on_delete_memory=self._confirm_delete_memory,
        )

    def _configure_chat_tags(self) -> None:
        self.conversation.tag_configure(
            "user_label",
            foreground="#b7aaff",
            font=("Segoe UI Semibold", 9),
            justify="right",
            rmargin=18,
            spacing1=16,
        )
        self.conversation.tag_configure(
            "user_time",
            foreground=MUTED,
            font=("Segoe UI", 8),
        )
        self.conversation.tag_configure(
            "user_text",
            foreground=TEXT,
            background=USER_BG,
            font=("Segoe UI", 11),
            justify="right",
            lmargin1=130,
            lmargin2=130,
            rmargin=18,
            spacing1=8,
            spacing3=14,
        )
        self.conversation.tag_configure(
            "agent_label",
            foreground=ACCENT,
            font=("Segoe UI Semibold", 9),
            lmargin1=18,
            spacing1=16,
        )
        self.conversation.tag_configure(
            "agent_time",
            foreground=MUTED,
            font=("Segoe UI", 8),
        )
        self.conversation.tag_configure(
            "agent_text",
            foreground="#e4e7ee",
            font=("Segoe UI", 11),
            lmargin1=18,
            lmargin2=18,
            rmargin=36,
            spacing1=5,
            spacing3=12,
        )
        self.conversation.tag_configure(
            "thinking",
            foreground=MUTED,
            font=("Segoe UI Italic", 10),
            lmargin1=18,
            spacing1=5,
            spacing3=12,
        )
        self.conversation.tag_configure(
            "error_text",
            foreground=DANGER,
            background=DANGER_SOFT,
            font=("Segoe UI", 10),
            lmargin1=18,
            lmargin2=18,
            rmargin=36,
            spacing1=8,
            spacing3=12,
        )
        self.md_renderer = MarkdownTextRenderer(self.conversation)
        self.conversation.tag_configure(
            "welcome",
            foreground=TEXT,
            font=("Segoe UI Semibold", 22),
            justify="center",
            spacing1=110,
            spacing3=8,
        )
        self.conversation.tag_configure(
            "welcome_sub",
            foreground=MUTED,
            font=("Segoe UI", 11),
            justify="center",
            spacing3=20,
        )

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-n>", lambda _e: self._start_new_conversation())
        self.root.bind("<Control-f>", lambda _e: self._focus_search())
        self.root.bind("<Control-m>", lambda _e: self._toggle_memory_panel())

    def _on_sidebar_wheel(self, event) -> None:
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is None or not str(widget).startswith(str(self.sidebar_canvas)):
            return
        if self.sidebar_canvas.winfo_height() < self.sidebar_list_frame.winfo_reqheight():
            self.sidebar_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _focus_search(self) -> None:
        self.search_entry.focus_set()

    def _on_search_focus_in(self, _event=None) -> None:
        self._search_has_focus = True
        if self._search_var.get() == SEARCH_PLACEHOLDER:
            self.search_entry.delete(0, tk.END)
            self.search_entry.configure(fg=TEXT)

    def _on_search_focus_out(self, _event=None) -> None:
        self._search_has_focus = False
        if not self._search_var.get().strip():
            self.search_entry.delete(0, tk.END)
            self.search_entry.configure(fg=MUTED)
            self.search_entry.insert(0, SEARCH_PLACEHOLDER)

    def _clear_search(self) -> None:
        self.search_entry.delete(0, tk.END)
        if not self._search_has_focus:
            self.search_entry.configure(fg=MUTED)
            self.search_entry.insert(0, SEARCH_PLACEHOLDER)
        self._render_conversation_list()

    def _on_input_focus_in(self, _event=None) -> None:
        self.input_frame.configure(highlightbackground=ACCENT)
        if self._input_has_placeholder:
            self.input.delete("1.0", tk.END)
            self.input.configure(fg=TEXT)
            self._input_has_placeholder = False

    def _on_input_focus_out(self, _event=None) -> None:
        self.input_frame.configure(highlightbackground=BORDER)
        if not self.input.get("1.0", "end-1c").strip():
            self.input.delete("1.0", tk.END)
            self.input.configure(fg=MUTED)
            self.input.insert("1.0", INPUT_PLACEHOLDER)
            self._input_has_placeholder = True

    def _get_search_query(self) -> str:
        val = self._search_var.get().strip()
        if val == SEARCH_PLACEHOLDER:
            return ""
        return val.lower()

    def _refresh_conversations(self, select_latest: bool = False) -> None:
        def worker() -> None:
            try:
                convs = self.api.list_conversations(USER_ID)
                self.events.put(("conversations_loaded", (convs, select_latest)))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _render_conversation_list(self) -> None:
        query = self._get_search_query()
        if query:
            self.clear_search_btn.pack(side="right", padx=(0, 4))
        else:
            self.clear_search_btn.pack_forget()

        for child in self.sidebar_list_frame.winfo_children():
            child.destroy()

        filtered = [
            c
            for c in self.conversations
            if not query or query in (c.get("title") or "").lower()
        ]
        self.conv_count_label.configure(text=str(len(self.conversations)))

        if not filtered:
            empty_msg = (
                "No matching conversations" if query else "No conversations yet"
            )
            tk.Label(
                self.sidebar_list_frame,
                text=empty_msg,
                fg=MUTED,
                bg=SIDEBAR,
                font=("Segoe UI", 9),
                pady=24,
            ).pack(fill="x")
            return

        for conv in filtered:
            row = ConversationRow(
                self.sidebar_list_frame,
                conversation=conv,
                is_active=(conv["id"] == self.conversation_id),
                on_select=self._select_conversation,
                on_delete=self._confirm_delete_conversation,
            )
            row.pack(fill="x", pady=2, padx=4)

    def _update_header(self) -> None:
        if self.conversation_id:
            active_conv = next(
                (c for c in self.conversations if c["id"] == self.conversation_id),
                None,
            )
            if active_conv and active_conv.get("title"):
                self.conversation_title = active_conv["title"]
            self.header_title.configure(text=truncate_text(self.conversation_title, 70))
            updated = (
                format_relative_time(active_conv.get("updated_at"))
                if active_conv
                else ""
            )
            subtitle = (
                f"Agent Twin · Updated {updated}"
                if updated
                else "Agent Twin · Active conversation"
            )
            self.header_subtitle.configure(text=subtitle)
            self.delete_active_btn.configure(
                state="disabled" if self.busy else "normal",
                fg=DANGER if not self.busy else "#525866",
            )
        else:
            self.header_title.configure(text="New conversation")
            mem_count = len(self.memories)
            if mem_count:
                noun = "memory" if mem_count == 1 else "memories"
                self.header_subtitle.configure(
                    text=f"Agent Twin · {mem_count} long-term {noun} active"
                )
            else:
                self.header_subtitle.configure(
                    text="Agent Twin · Ready for a new topic"
                )
            self.delete_active_btn.configure(state="disabled", fg="#525866")

    def _toggle_memory_panel(self) -> None:
        if self._memory_panel_visible:
            self.memory_panel.pack_forget()
            self.memory_divider.pack_forget()
            self._memory_panel_visible = False
        else:
            self.memory_divider.pack(side="left", fill="y")
            self.memory_panel.pack(side="left", fill="y")
            self._memory_panel_visible = True
            self._refresh_memories(notify_on_change=False)
        self._update_memory_button_style()

    def _update_memory_button_style(self, highlighted: bool = False) -> None:
        count = len(self.memories)
        noun = "memory" if count == 1 else "memories"
        self.sidebar_memory_label.configure(text=f"{count} {noun}")
        if highlighted:
            self.memory_toggle_btn.configure(
                text=f"●  Memory updated ({count})",
                bg=ACCENT_SOFT,
                fg=GREEN,
            )
        elif self._memory_panel_visible:
            self.memory_toggle_btn.configure(
                text=f"Memories ({count})",
                bg=ACCENT_SOFT,
                fg="#c8c4ff",
            )
        else:
            self.memory_toggle_btn.configure(
                text=f"Memories ({count})",
                bg=PANEL,
                fg=TEXT_SECONDARY,
            )

    def _refresh_capabilities(self) -> None:
        def worker() -> None:
            try:
                caps = self.api.get_capabilities()
                self.events.put(("capabilities_loaded", caps))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _format_tool_labels(tool_name: str) -> tuple[str, str]:
        lowered = tool_name.lower()
        if "search" in lowered and "gmail" in lowered:
            return "●  Searching Gmail...", "Searching Gmail messages..."
        if ("getmessage" in lowered or "getthread" in lowered or "get_message" in lowered or "get_thread" in lowered) and "gmail" in lowered:
            return "●  Reading email...", "Reading email contents..."
        if "draft" in lowered and "gmail" in lowered:
            return "●  Creating draft...", "Creating Gmail draft..."
        if "send" in lowered and "gmail" in lowered:
            return "●  Sending email...", "Sending email..."
        if tool_name == "email_assistant_tool" or "gmail" in lowered:
            return "●  Checking Gmail...", "Working with Gmail assistant..."
        pretty = tool_name.replace("_", " ").strip().title() or "Tool"
        return f"●  Using {pretty}...", f"Running {pretty}..."

    def _refresh_memories(self, notify_on_change: bool = False) -> None:
        self._memory_request_seq += 1
        seq = self._memory_request_seq

        def worker() -> None:
            try:
                memories = self.api.list_memories(USER_ID)
                self.events.put(("memories_loaded", (seq, memories, notify_on_change)))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _save_memory(
        self,
        memory_id: str | None,
        category: str,
        content: str,
        importance: int,
    ) -> None:
        self._memory_request_seq += 1
        self._set_status("●  Saving memory...", ACCENT)

        def worker() -> None:
            try:
                if memory_id:
                    self.api.update_memory(memory_id, category, content, importance, USER_ID)
                else:
                    self.api.create_memory(category, content, importance, USER_ID)
                self.events.put(("memory_saved", None))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_delete_memory(self, memory: dict) -> None:
        short_content = truncate_text(memory.get("content", ""), 60)
        confirmed = messagebox.askyesno(
            "Delete memory",
            f'Forget this long-term memory?\n\n"{short_content}"',
            parent=self.root,
        )
        if not confirmed:
            return

        mem_id = memory["id"]
        self._memory_request_seq += 1
        self._set_status("●  Deleting memory...", WARNING)

        def worker() -> None:
            try:
                self.api.delete_memory(mem_id, USER_ID)
                self.events.put(("memory_deleted", mem_id))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _start_new_conversation(self) -> None:
        if self.busy:
            return
        self._pending_title_conv_id = None
        self._pending_provisional_title = None
        self._cancel_title_polls()
        self.conversation_id = None
        self.conversation_title = "New conversation"
        self._update_header()
        self._render_conversation_list()
        self._show_welcome()
        self.input.focus_set()

    def _select_conversation(self, conversation_id: str) -> None:
        if self.busy or conversation_id == self.conversation_id:
            return
        self._activate_conversation(conversation_id)

    def _activate_conversation(self, conversation_id: str) -> None:
        self._history_request_seq += 1
        seq = self._history_request_seq
        self.conversation_id = conversation_id
        matching = next(
            (c for c in self.conversations if c["id"] == conversation_id), None
        )
        self.conversation_title = (
            matching.get("title") if matching else "Conversation"
        )
        self._update_header()
        self._render_conversation_list()
        self._set_status("●  Loading...", ACCENT)

        def worker() -> None:
            try:
                data = self.api.get_history(conversation_id)
                self.events.put(("history_loaded", (seq, data)))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _delete_active_conversation(self) -> None:
        if self.conversation_id and not self.busy:
            self._confirm_delete_conversation(
                self.conversation_id, self.conversation_title
            )

    def _confirm_delete_conversation(self, conv_id: str, title: str) -> None:
        if self.busy:
            return
        short_title = truncate_text(title, 48)
        confirmed = messagebox.askyesno(
            "Delete conversation",
            f'Delete "{short_title}"?\n\nThis will permanently remove its messages and memory.',
            parent=self.root,
        )
        if not confirmed:
            return

        self._set_status("●  Deleting...", WARNING)

        def worker() -> None:
            try:
                self.api.delete_conversation(conv_id)
                self.events.put(("conversation_deleted", conv_id))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=worker, daemon=True).start()

    def _show_welcome(self) -> None:
        self._set_text("")
        self.conversation.configure(state="normal")
        self.conversation.insert(
            tk.END, "A little more you, in every conversation\n", "welcome"
        )
        self.conversation.insert(
            tk.END,
            "Your thoughtful AI companion, ready to help you explore, create, and get things done.",
            "welcome_sub",
        )
        self.conversation.configure(state="disabled")
        self.showing_welcome = True
        self.quick_prompts.pack(side="bottom", fill="x", padx=32, pady=(0, 12))

    def _clear_conversation_view(self) -> None:
        self._set_text("")
        self.showing_welcome = False
        self.quick_prompts.pack_forget()

    def _set_text(self, value: str) -> None:
        self.md_renderer.clear_tracked_widgets()
        self.conversation.configure(state="normal")
        self.conversation.delete("1.0", tk.END)
        if value:
            self.conversation.insert(tk.END, value)
        self.conversation.configure(state="disabled")

    def _append_message(
        self, role: str, content: str, created_at: str | None = None
    ) -> None:
        if self.showing_welcome:
            self._clear_conversation_view()
        self.quick_prompts.pack_forget()
        self.conversation.configure(state="normal")
        current_text = self.conversation.get("1.0", "end-1c")
        if current_text and not current_text.endswith("\n"):
            self.conversation.insert(tk.END, "\n")

        time_str = format_message_time(created_at)
        if role.lower() == "user":
            header = f"You  ·  {time_str}\n" if time_str else "You\n"
            self.conversation.insert(tk.END, header, "user_label")
            self.conversation.insert(tk.END, content.rstrip() + "\n", "user_text")
        else:
            header = f"Agent Twin  ·  {time_str}\n" if time_str else "Agent Twin\n"
            self.conversation.insert(tk.END, header, "agent_label")
            self.md_renderer.render(content, "agent_text")

        self.conversation.configure(state="disabled")
        self.showing_welcome = False
        self.conversation.see(tk.END)

    def _send_from_event(self, _event) -> str:
        self._send()
        return "break"

    def _insert_newline(self, _event) -> str:
        if self._input_has_placeholder:
            self.input.delete("1.0", tk.END)
            self.input.configure(fg=TEXT)
            self._input_has_placeholder = False
        self.input.insert(tk.INSERT, "\n")
        return "break"

    def _send_text(self, value: str) -> None:
        if self.busy:
            return
        self._send(value)

    def _send(self, text: str | None = None) -> None:
        if self.busy:
            return
        if text is not None:
            question = text.strip()
        elif self._input_has_placeholder:
            return
        else:
            question = self.input.get("1.0", "end-1c").strip()

        if not question:
            return

        if text is None:
            self.input.delete("1.0", tk.END)
            if self.input.focus_get() != self.input:
                self.input.configure(fg=MUTED)
                self.input.insert("1.0", INPUT_PLACEHOLDER)
                self._input_has_placeholder = True

        now_iso = datetime.now(timezone.utc).isoformat()
        self._append_message("user", question, created_at=now_iso)

        self.conversation.configure(state="normal")
        time_str = format_message_time(now_iso)
        header = f"Agent Twin  ·  {time_str}\n" if time_str else "Agent Twin\n"
        self.conversation.insert(tk.END, header, "agent_label")
        self.conversation.mark_set("stream_start", "end-1c")
        self.conversation.mark_gravity("stream_start", tk.LEFT)
        self.conversation.insert(tk.END, "Thinking...", "thinking")
        self.conversation.mark_set("stream_end", "end-1c")
        self.conversation.mark_gravity("stream_end", tk.RIGHT)
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

        self.busy = True
        self.has_streamed_tokens = False
        self.streamed_chunks = []
        self._sending_new_conversation = self.conversation_id is None
        self._cancel_title_polls()
        self.send_button.configure(state="disabled")
        self.delete_active_btn.configure(state="disabled", fg="#525866")
        self._set_status("●  Thinking...", ACCENT)

        target_conv_id = self.conversation_id
        message_id = str(uuid.uuid4())
        threading.Thread(
            target=self._stream_answer,
            args=(question, target_conv_id, message_id),
            daemon=True,
        ).start()

    def _stream_answer(
        self, question: str, conversation_id: str | None, message_id: str
    ) -> None:
        try:
            self.api.stream_chat(
                user_id=USER_ID,
                question=question,
                conversation_id=conversation_id,
                message_id=message_id,
                on_event=self._handle_sse_event,
            )
            self.events.put(("stream_end", None))
        except Exception as error:
            self.events.put(("stream_error", str(error)))

    def _handle_sse_event(self, event: dict) -> None:
        event_type = event.get("type")
        if event_type == "metadata":
            self.events.put(("metadata", event))
        elif event_type == "token":
            content = event.get("content")
            if content:
                self.events.put(("token", content))
        elif event_type == "tool_start":
            self.events.put(("tool_start", event.get("tool", "tool")))
        elif event_type == "tool_end":
            self.events.put(("tool_end", event.get("tool", "tool")))
        elif event_type == "error":
            self.events.put(("stream_error", event.get("message", "Unknown error")))

    def _poll_events(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "conversations_loaded":
                    convs, select_latest = value
                    self._on_conversations_loaded(convs, select_latest)
                elif kind == "history_loaded":
                    seq, data = value
                    self._on_history_loaded(seq, data)
                elif kind == "conversation_deleted":
                    self._on_conversation_deleted(str(value))
                elif kind == "memories_loaded":
                    seq, memories, notify_on_change = value
                    self._on_memories_loaded(seq, memories, notify_on_change)
                elif kind == "memory_saved":
                    self._set_status("●  Ready", GREEN)
                    self._refresh_memories(notify_on_change=True)
                elif kind == "memory_deleted":
                    self._on_memory_deleted(str(value))
                elif kind == "capabilities_loaded":
                    gmail_ok = bool(value.get("gmail_configured"))
                    if gmail_ok:
                        self.gmail_status_label.configure(
                            text="●  Gmail connected", fg=GREEN
                        )
                    else:
                        self.gmail_status_label.configure(
                            text="○  Gmail not configured", fg=MUTED
                        )
                elif kind == "metadata":
                    self._on_stream_metadata(value)
                elif kind == "tool_start":
                    status_label, thinking_label = self._format_tool_labels(str(value))
                    self._set_status(status_label, WARNING)
                    if not self.has_streamed_tokens:
                        self._replace_stream_range(thinking_label, "thinking")
                elif kind == "tool_end":
                    if not self.has_streamed_tokens:
                        self._set_status("●  Preparing reply...", ACCENT)
                        self._replace_stream_range("Preparing response...", "thinking")
                elif kind == "token":
                    self._on_stream_token(str(value))
                elif kind == "stream_end":
                    self._finish_stream()
                elif kind == "stream_error":
                    self._finish_stream(error_message=str(value))
                elif kind == "error":
                    self._show_error(str(value))
        except queue.Empty:
            pass
        self.root.after(30, self._poll_events)

    def _cancel_title_polls(self) -> None:
        for after_id in self._title_poll_after_ids:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass
        self._title_poll_after_ids.clear()

    def _schedule_post_turn_refresh(self, check_title: bool) -> None:
        self._cancel_title_polls()
        for delay_ms in (1500, 3500, 7000):
            after_id = self.root.after(
                delay_ms, lambda ct=check_title: self._poll_post_turn_updates(ct)
            )
            self._title_poll_after_ids.append(after_id)

    def _poll_post_turn_updates(self, check_title: bool) -> None:
        if self.busy:
            return
        if check_title and self._pending_title_conv_id:
            self._refresh_conversations(select_latest=False)
        self._refresh_memories(notify_on_change=True)

    def _poll_generated_title(self) -> None:
        if self._pending_title_conv_id and not self.busy:
            self._refresh_conversations(select_latest=False)

    def _on_memories_loaded(
        self, seq: int, memories: list[dict], notify_on_change: bool
    ) -> None:
        if seq < self._memory_request_seq:
            return
        snapshot = tuple(
            (
                m.get("id", ""),
                m.get("category", ""),
                m.get("content", ""),
                int(m.get("importance", 3)),
            )
            for m in memories
        )
        changed = bool(self._memory_snapshot != snapshot)
        self.memories = memories
        self._memory_snapshot = snapshot
        self.memory_panel.set_memories(memories)
        self._update_header()

        if notify_on_change and changed:
            self._update_memory_button_style(highlighted=True)
            if self._memory_highlight_after_id:
                try:
                    self.root.after_cancel(self._memory_highlight_after_id)
                except tk.TclError:
                    pass
            self._memory_highlight_after_id = self.root.after(
                3500, lambda: self._update_memory_button_style(highlighted=False)
            )
        else:
            self._update_memory_button_style(highlighted=False)

    def _on_memory_deleted(self, deleted_id: str) -> None:
        self._memory_request_seq += 1
        self.memories = [m for m in self.memories if m.get("id") != deleted_id]
        self._memory_snapshot = tuple(
            (
                m.get("id", ""),
                m.get("category", ""),
                m.get("content", ""),
                int(m.get("importance", 3)),
            )
            for m in self.memories
        )
        self.memory_panel.set_memories(self.memories)
        self._update_memory_button_style(highlighted=False)
        self._update_header()
        self._set_status("●  Ready", GREEN)

    def _on_conversations_loaded(
        self, conversations: list[dict], select_latest: bool
    ) -> None:
        self.conversations = conversations
        if self._pending_title_conv_id:
            pending_conv = next(
                (c for c in conversations if c["id"] == self._pending_title_conv_id),
                None,
            )
            if pending_conv and pending_conv.get("title") != self._pending_provisional_title:
                self._pending_title_conv_id = None
                self._pending_provisional_title = None
        self._render_conversation_list()
        if select_latest:
            if self.conversations:
                self._activate_conversation(self.conversations[0]["id"])
            else:
                self._start_new_conversation()
        else:
            self._update_header()

    def _on_history_loaded(self, seq: int, data: dict) -> None:
        if seq != self._history_request_seq:
            return
        conv = data.get("conversation", {})
        self.conversation_id = conv.get("id", self.conversation_id)
        self.conversation_title = conv.get("title", self.conversation_title)
        self._update_header()
        self._clear_conversation_view()
        messages = data.get("messages", [])
        if messages:
            for msg in messages:
                self._append_message(
                    msg["role"], msg["content"], created_at=msg.get("created_at")
                )
        else:
            self._show_welcome()
        self._set_status("●  Ready", GREEN)

    def _on_conversation_deleted(self, deleted_id: str) -> None:
        if self._pending_title_conv_id == deleted_id:
            self._pending_title_conv_id = None
            self._pending_provisional_title = None
            self._cancel_title_polls()
        self.conversations = [c for c in self.conversations if c["id"] != deleted_id]
        if self.conversation_id == deleted_id:
            self.conversation_id = None
            if self.conversations:
                self._activate_conversation(self.conversations[0]["id"])
            else:
                self._start_new_conversation()
        else:
            self._render_conversation_list()
            self._update_header()
        self._set_status("●  Ready", GREEN)

    def _on_stream_metadata(self, meta: dict) -> None:
        conv_id = meta.get("conversation_id")
        title = meta.get("title") or "New Chat"
        if not conv_id:
            return
        self.conversation_id = conv_id
        self.conversation_title = title
        if self._sending_new_conversation:
            self._pending_title_conv_id = conv_id
            self._pending_provisional_title = title
        now_iso = datetime.now(timezone.utc).isoformat()
        existing = next((c for c in self.conversations if c["id"] == conv_id), None)
        if existing:
            existing["title"] = title
            existing["updated_at"] = now_iso
        else:
            self.conversations.insert(
                0,
                {
                    "id": conv_id,
                    "title": title,
                    "thread_id": "",
                    "created_at": now_iso,
                    "updated_at": now_iso,
                },
            )
        self._update_header()
        self._render_conversation_list()

    def _replace_stream_range(self, text: str, tag: str) -> None:
        self.conversation.configure(state="normal")
        self.conversation.delete("stream_start", "stream_end")
        self.conversation.insert("stream_start", text, tag)
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

    def _on_stream_token(self, chunk: str) -> None:
        self.conversation.configure(state="normal")
        if not self.has_streamed_tokens:
            self.conversation.delete("stream_start", "stream_end")
            self.has_streamed_tokens = True
            self._set_status("●  Responding...", ACCENT)
        self.streamed_chunks.append(chunk)
        self.conversation.insert("stream_end", chunk, "agent_text")
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

    def _finish_stream(self, error_message: str | None = None) -> None:
        if not self.busy:
            return
        self.busy = False
        self.send_button.configure(state="normal")

        full_text = "".join(self.streamed_chunks)
        self.conversation.configure(state="normal")
        if full_text:
            self.conversation.delete("stream_start", "stream_end")
            self.md_renderer.render(full_text, "agent_text")
        elif not error_message:
            self.conversation.delete("stream_start", "stream_end")
        if error_message:
            if not full_text:
                self.conversation.delete("stream_start", "stream_end")
            self.conversation.insert(
                tk.END, f"\nCould not complete the request: {error_message}\n", "error_text"
            )
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

        if error_message:
            self._set_status("●  Connection issue", DANGER)
        else:
            self._set_status("●  Ready", GREEN)

        was_new = self._sending_new_conversation
        self._sending_new_conversation = False

        self._update_header()
        self._refresh_conversations(select_latest=False)
        if not error_message:
            self._refresh_memories(notify_on_change=True)
            self._schedule_post_turn_refresh(
                check_title=bool(was_new and self._pending_title_conv_id)
            )

    def _set_status(self, text: str, color: str) -> None:
        self.status.configure(text=text, fg=color)

    def _show_error(self, message: str) -> None:
        self._set_status("●  Connection issue", DANGER)
        self.conversation.configure(state="normal")
        self.conversation.insert(
            tk.END, f"\nCould not complete the request: {message}\n", "error_text"
        )
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

    def close(self) -> None:
        self._cancel_title_polls()
        if self._memory_highlight_after_id:
            try:
                self.root.after_cancel(self._memory_highlight_after_id)
            except tk.TclError:
                pass
        self.root.destroy()


def _start_api_server() -> tuple[uvicorn.Server, threading.Thread, str]:
    source_directory = Path(__file__).resolve().parent.parent
    if str(source_directory) not in sys.path:
        sys.path.insert(0, str(source_directory))
    from main import app

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(
        target=lambda: asyncio.run(server.serve(sockets=[listener])),
        name="mydigitaltwin-api",
        daemon=True,
    )
    thread.start()

    for _ in range(300):
        if server.started:
            return server, thread, f"http://127.0.0.1:{port}"
        if not thread.is_alive():
            raise RuntimeError("The local API server stopped during startup.")
        threading.Event().wait(0.05)
    server.should_exit = True
    raise RuntimeError("The local API server did not start in time.")


def main() -> None:
    _enable_dpi_awareness()
    server, server_thread, base_url = _start_api_server()
    root = tk.Tk()
    DesktopApp(root, base_url)
    try:
        root.mainloop()
    finally:
        server.should_exit = True
        server_thread.join(timeout=5)
