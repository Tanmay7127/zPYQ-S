"""Optional UI smoke test. Skipped if the system cannot create native windows."""
import tempfile
import unittest
from pathlib import Path
import tkinter as tk
from pyq_vault.ui import VaultApp

class DesktopSmokeTest(unittest.TestCase):
    def test_build_and_navigate(self):
        try:
            root=tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"No usable graphical display: {exc}")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                app=VaultApp(root,Path(tmp)/"smoke.sqlite")
                root.update_idletasks()
                for view in ("papers","profiles","analysis","history","scan"):
                    app.show(view)
                    root.update_idletasks()
                    self.assertEqual(app.current,view)
                self.assertEqual(app.root.title(),"PYQ Vault — Question paper workspace")
        finally:
            root.destroy()
if __name__=="__main__": unittest.main()
