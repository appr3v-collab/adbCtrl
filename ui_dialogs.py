import tkinter as tk
from tkinter import ttk


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_win = None
        self.after_id = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, event=None):
        self.hide()
        self.after_id = self.widget.after(450, self.show)

    def show(self):
        if self.tip_win or not self.text:
            return
        x = self.widget.winfo_rootx() + 14
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip_win = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        lbl = tk.Label(
            tw, text=self.text, justify="left", background="#252526",
            foreground="#f5f5f5", relief="solid", borderwidth=1,
            font=("DejaVu Sans", 9), padx=8, pady=4, wraplength=280
        )
        lbl.pack()

    def hide(self, event=None):
        if self.after_id:
            self.widget.after_cancel(self.after_id)
            self.after_id = None
        if self.tip_win:
            self.tip_win.destroy()
            self.tip_win = None


def open_popout_manual(parent, content):
    win = tk.Toplevel(parent)
    win.title("ADB Phone Controller - User Manual")
    win.geometry("760x660")
    sc = ttk.Scrollbar(win)
    sc.pack(side="right", fill="y")
    t = tk.Text(
        win, wrap="word", yscrollcommand=sc.set,
        font=("DejaVu Sans Mono", 11), bg="#1e1e1e", fg="#f5f5f5",
        padx=16, pady=16
    )
    t.pack(fill="both", expand=True)
    sc.config(command=t.yview)
    t.insert("1.0", content)
    t.config(state="disabled")
    return win


def open_add_macro_dialog(parent, on_save):
    win = tk.Toplevel(parent)
    win.title("Add Custom Macro")
    win.geometry("360x185")
    win.resizable(False, False)

    ttk.Label(win, text="Button Label:").pack(anchor="w", padx=12, pady=(10, 2))
    lbl_var = tk.StringVar()
    ttk.Entry(win, textvariable=lbl_var, width=34).pack(padx=12, fill="x")

    ttk.Label(win, text="ADB Shell Command:").pack(anchor="w", padx=12, pady=(8, 2))
    cmd_var = tk.StringVar()
    c_ent = ttk.Entry(win, textvariable=cmd_var, width=34)
    c_ent.pack(padx=12, fill="x")

    def save_macro():
        name, cmd = lbl_var.get().strip(), cmd_var.get().strip()
        if name and cmd:
            on_save(name, cmd)
            win.destroy()

    c_ent.bind("<Return>", lambda e: save_macro())
    ttk.Button(win, text="Save Macro", command=save_macro).pack(pady=12)
    return win
