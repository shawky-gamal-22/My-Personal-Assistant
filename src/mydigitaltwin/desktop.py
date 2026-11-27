import asyncio
import json
import queue
import socket
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import uvicorn


BACKGROUND = "#111318"
SIDEBAR = "#17191f"
PANEL = "#1c1f27"
PANEL_HOVER = "#252933"
TEXT = "#f3f4f6"
MUTED = "#9298a5"
ACCENT = "#8b7cff"
GREEN = "#62d69b"


class DesktopApp:
    def __init__(self, root: tk.Tk, base_url: str):
        self.root = root
        self.base_url = base_url
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.thread_id: str | None = None
        self.busy = False
        self.showing_welcome = False
        self.session_ids: list[str] = []

        self.root.title("MyDigitalTwin")
        self.root.geometry("1180x760")
        self.root.minsize(900, 620)
        self.root.configure(bg=BACKGROUND)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self._style()
        self._build_layout()
        self._load_sessions()
        self._poll_events()

    def _style(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "TButton",
            font=("Segoe UI", 10),
            background=PANEL,
            foreground=TEXT,
            borderwidth=0,
            padding=(12, 9),
        )
        style.map("TButton", background=[("active", PANEL_HOVER)])

    def _build_layout(self) -> None:
        self.sidebar = tk.Frame(self.root, bg=SIDEBAR, width=250)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=SIDEBAR)
        brand.pack(fill="x", padx=20, pady=(22, 24))
        mark = tk.Label(
            brand,
            text="M",
            font=("Segoe UI", 14, "bold"),
            fg="white",
            bg=ACCENT,
            width=2,
            height=1,
            pady=5,
        )
        mark.pack(side="left")
        tk.Label(
            brand,
            text="MyDigitalTwin",
            font=("Segoe UI Semibold", 13),
            fg=TEXT,
            bg=SIDEBAR,
        ).pack(side="left", padx=10)

        ttk.Button(
            self.sidebar,
            text="+    New conversation",
            command=self._new_session,
        ).pack(fill="x", padx=14, pady=(0, 24))

        tk.Label(
            self.sidebar,
            text="YOUR CONVERSATIONS",
            font=("Segoe UI", 8, "bold"),
            fg=MUTED,
            bg=SIDEBAR,
        ).pack(anchor="w", padx=20, pady=(0, 9))
        self.session_list = tk.Listbox(
            self.sidebar,
            bg=SIDEBAR,
            fg="#c7cad2",
            selectbackground=PANEL_HOVER,
            selectforeground=TEXT,
            highlightthickness=0,
            borderwidth=0,
            activestyle="none",
            font=("Segoe UI", 10),
            selectmode=tk.SINGLE,
        )
        self.session_list.pack(fill="both", expand=True, padx=10)
        self.session_list.bind("<<ListboxSelect>>", self._select_session)

        profile = tk.Frame(self.sidebar, bg=SIDEBAR)
        profile.pack(fill="x", padx=16, pady=16)
        tk.Frame(profile, bg="#343844", height=1).pack(fill="x", pady=(0, 14))
        tk.Label(
            profile,
            text="●",
            fg=GREEN,
            bg=SIDEBAR,
            font=("Segoe UI", 11),
        ).pack(side="left")
        tk.Label(
            profile,
            text="  Local workspace",
            fg="#c7cad2",
            bg=SIDEBAR,
            font=("Segoe UI", 9),
        ).pack(side="left")

        content = tk.Frame(self.root, bg=BACKGROUND)
        content.pack(side="left", fill="both", expand=True)
        header = tk.Frame(content, bg=BACKGROUND, height=62)
        header.pack(fill="x", padx=30)
        header.pack_propagate(False)
        tk.Label(
            header,
            text="Agent Twin",
            fg=TEXT,
            bg=BACKGROUND,
            font=("Segoe UI Semibold", 12),
        ).pack(side="left", pady=18)
        self.status = tk.Label(
            header,
            text="●  Ready",
            fg=GREEN,
            bg=BACKGROUND,
            font=("Segoe UI", 9),
        )
        self.status.pack(side="right", pady=20)
        tk.Frame(content, bg="#262932", height=1).pack(fill="x")

        chat_frame = tk.Frame(content, bg=BACKGROUND)
        self.conversation = tk.Text(
            chat_frame,
            bg=BACKGROUND,
            fg=TEXT,
            font=("Segoe UI", 11),
            wrap="word",
            padx=28,
            pady=24,
            borderwidth=0,
            highlightthickness=0,
            state="disabled",
            cursor="arrow",
            spacing1=4,
            spacing3=8,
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
        )
        scrollbar.pack(side="right", fill="y")
        self.conversation.tag_configure(
            "user_label",
            foreground="#b7aaff",
            font=("Segoe UI Semibold", 9),
            justify="right",
            rmargin=18,
            spacing1=16,
        )
        self.conversation.tag_configure(
            "user_text",
            foreground=TEXT,
            background="#28253b",
            font=("Segoe UI", 11),
            justify="right",
            lmargin1=110,
            lmargin2=110,
            rmargin=18,
            spacing1=7,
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
            "agent_text",
            foreground="#e1e3e8",
            font=("Segoe UI", 11),
            lmargin1=18,
            lmargin2=18,
            rmargin=100,
            spacing1=7,
            spacing3=14,
        )
        self.conversation.tag_configure(
            "welcome",
            foreground=TEXT,
            font=("Segoe UI Semibold", 23),
            justify="center",
            spacing1=100,
            spacing3=8,
        )
        self.conversation.tag_configure(
            "welcome_sub",
            foreground=MUTED,
            font=("Segoe UI", 11),
            justify="center",
            spacing3=20,
        )

        self.quick_prompts = tk.Frame(content, bg=BACKGROUND)
        self.quick_prompts.pack(
            side="bottom", fill="x", padx=34, pady=(0, 12)
        )
        for prompt in (
            "Help me think through an idea",
            "Explain something simply",
            "Help me get started",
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
                padx=12,
                pady=8,
                font=("Segoe UI", 9),
                cursor="hand2",
            )
            button.pack(side="left", padx=(0, 8))

        composer = tk.Frame(content, bg=BACKGROUND)
        composer.pack(side="bottom", fill="x", padx=30, pady=(0, 12))
        self.input_frame = tk.Frame(
            composer, bg=PANEL, highlightthickness=1, highlightbackground="#303440"
        )
        self.input_frame.pack(fill="x")
        self.input = tk.Text(
            self.input_frame,
            height=3,
            bg=PANEL,
            fg=TEXT,
            insertbackground=TEXT,
            font=("Segoe UI", 11),
            wrap="word",
            padx=14,
            pady=12,
            borderwidth=0,
            highlightthickness=0,
        )
        self.input.pack(side="left", fill="both", expand=True)
        self.input.bind("<Return>", self._send_from_event)
        self.input.bind("<Shift-Return>", self._insert_newline)
        self.send_button = tk.Button(
            self.input_frame,
            text="Send",
            command=self._send,
            bg=ACCENT,
            fg="white",
            activebackground="#7867f0",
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
            text="MyDigitalTwin can make mistakes. Review important information.",
            fg="#727887",
            bg=BACKGROUND,
            font=("Segoe UI", 8),
        )
        self.footer.pack(side="bottom", pady=(0, 10))
        chat_frame.pack(side="top", fill="both", expand=True, padx=20)

    def _request(self, path: str, method: str = "GET", data: dict | None = None):
        payload = None if data is None else json.dumps(data).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=payload,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Server returned {error.code}: {detail}") from error
        except URLError as error:
            raise RuntimeError(f"Could not reach the local app: {error.reason}") from error

    def _load_sessions(self) -> None:
        try:
            response = self._request("/sessions/user/desktop")
            self.session_ids = response["sessions"]
            if self.session_ids:
                self._refresh_session_list()
                self._activate_session(self.session_ids[-1])
            else:
                self._new_session()
        except Exception as error:
            self._show_error(error)

    def _refresh_session_list(self) -> None:
        self.session_list.delete(0, tk.END)
        for thread_id in self.session_ids:
            self.session_list.insert(tk.END, f"Conversation  {thread_id[-6:]}")
        if self.thread_id in self.session_ids:
            self.session_list.selection_set(self.session_ids.index(self.thread_id))

    def _new_session(self) -> None:
        if self.busy:
            return
        try:
            response = self._request(
                "/sessions/", method="POST", data={"user_id": "desktop"}
            )
            self.thread_id = response["thread_id"]
            if self.thread_id not in self.session_ids:
                self.session_ids.append(self.thread_id)
            self._refresh_session_list()
            self._clear_conversation()
            self._show_welcome()
        except Exception as error:
            self._show_error(error)

    def _activate_session(self, thread_id: str) -> None:
        self.thread_id = thread_id
        try:
            response = self._request(f"/sessions/{thread_id}/history")
            self._clear_conversation()
            messages = response["messages"]
            if messages:
                for message in messages:
                    self._append_message(message["role"], message["content"])
            else:
                self._show_welcome()
        except Exception as error:
            self._show_error(error)

    def _select_session(self, _event=None) -> None:
        selection = self.session_list.curselection()
        if selection and not self.busy:
            self._activate_session(self.session_ids[selection[0]])

    def _show_welcome(self) -> None:
        self._set_text("")
        self.conversation.configure(state="normal")
        self.conversation.insert(tk.END, "A little more you, in every conversation\n", "welcome")
        self.conversation.insert(
            tk.END,
            "Your thoughtful AI companion, ready to help you explore, create, and get things done.",
            "welcome_sub",
        )
        self.conversation.configure(state="disabled")
        self.showing_welcome = True
        self.quick_prompts.pack(side="bottom", fill="x", padx=34, pady=(0, 12))

    def _clear_conversation(self) -> None:
        self._set_text("")
        self.showing_welcome = False
        self.quick_prompts.pack_forget()

    def _set_text(self, value: str) -> None:
        self.conversation.configure(state="normal")
        self.conversation.delete("1.0", tk.END)
        if value:
            self.conversation.insert(tk.END, value)
        self.conversation.configure(state="disabled")

    def _append_message(self, role: str, content: str) -> None:
        if self.showing_welcome:
            self._clear_conversation()
        self.quick_prompts.pack_forget()
        self.conversation.configure(state="normal")
        current_text = self.conversation.get("1.0", "end-1c")
        if current_text and not current_text.endswith("\n"):
            self.conversation.insert(tk.END, "\n")
        if role.lower() == "user":
            self.conversation.insert(tk.END, "You\n", "user_label")
            self.conversation.insert(tk.END, content.rstrip() + "\n", "user_text")
        else:
            self.conversation.insert(tk.END, "Agent Twin\n", "agent_label")
            self.conversation.insert(tk.END, content.rstrip() + "\n", "agent_text")
        self.conversation.configure(state="disabled")
        self.showing_welcome = False
        self.conversation.see(tk.END)

    def _send_from_event(self, _event):
        self._send()
        return "break"

    def _insert_newline(self, _event):
        self.input.insert(tk.INSERT, "\n")
        return "break"

    def _send_text(self, value: str) -> None:
        if self.busy:
            return
        self.input.delete("1.0", tk.END)
        self._send(value)

    def _send(self, text: str | None = None) -> None:
        if self.busy:
            return
        question = text if text is not None else self.input.get("1.0", "end-1c").strip()
        if not question:
            return
        if not self.thread_id:
            self._new_session()
            if not self.thread_id:
                return

        self.input.delete("1.0", tk.END)
        self._append_message("User", question)
        self.conversation.configure(state="normal")
        self.conversation.insert(tk.END, "Agent Twin\n", "agent_label")
        self.conversation.configure(state="disabled")
        self.busy = True
        self.send_button.configure(state="disabled")
        self.status.configure(text="●  Thinking...", fg=ACCENT)
        threading.Thread(
            target=self._stream_answer,
            args=(question, self.thread_id),
            daemon=True,
        ).start()

    def _stream_answer(self, question: str, thread_id: str) -> None:
        try:
            payload = json.dumps(
                {"question": question, "thread_id": thread_id}
            ).encode("utf-8")
            request = Request(
                self.base_url + "/chat/stream",
                data=payload,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=180) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8").strip()
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[6:])
                    if event["type"] == "token":
                        self.events.put(("token", event["content"]))
                    elif event["type"] == "done":
                        self.events.put(("done", None))
        except Exception as error:
            self.events.put(("error", str(error)))

    def _poll_events(self) -> None:
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "token":
                    self.conversation.configure(state="normal")
                    self.conversation.insert(tk.END, str(value), "agent_text")
                    self.conversation.configure(state="disabled")
                    self.conversation.see(tk.END)
                elif event == "done":
                    self._finish_response()
                elif event == "error":
                    self._finish_response()
                    self._show_error(value)
        except queue.Empty:
            pass
        self.root.after(40, self._poll_events)

    def _finish_response(self) -> None:
        self.busy = False
        self.send_button.configure(state="normal")
        self.status.configure(text="●  Ready", fg=GREEN)
        self._load_session_ids()

    def _load_session_ids(self) -> None:
        try:
            self.session_ids = self._request("/sessions/user/desktop")["sessions"]
            if self.thread_id and self.thread_id not in self.session_ids:
                self.session_ids.append(self.thread_id)
            self._refresh_session_list()
        except Exception as error:
            self._show_error(error)

    def _show_error(self, error) -> None:
        message = str(error)
        self.status.configure(text="●  Connection issue", fg="#ff8e8e")
        self.conversation.configure(state="normal")
        self.conversation.insert(tk.END, f"\nCould not complete the request: {message}\n", "agent_text")
        self.conversation.configure(state="disabled")
        self.conversation.see(tk.END)

    def close(self) -> None:
        self.root.destroy()


def _start_api_server() -> tuple[uvicorn.Server, threading.Thread, str]:
    source_directory = Path(__file__).resolve().parent.parent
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
    server, server_thread, base_url = _start_api_server()
    root = tk.Tk()
    DesktopApp(root, base_url)
    try:
        root.mainloop()
    finally:
        server.should_exit = True
        server_thread.join(timeout=5)

