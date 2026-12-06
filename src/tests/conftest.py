import tkinter as tk
import pytest


@pytest.fixture(scope="session")
def tk_root():
    """Single Tk root for the test session to avoid Tcl re-init bugs on Windows."""
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()

