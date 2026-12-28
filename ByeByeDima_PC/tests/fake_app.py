"""Small Tk GUI used by freeze/play tests as a stand-in user application."""

import sys
import tkinter as tk

title = sys.argv[1] if len(sys.argv) > 1 else "BBD Test App"
root = tk.Tk()
root.title(title)
root.geometry("520x300+120+120")
root.configure(bg="#101018")
label = tk.Label(root, text=title, font=("Segoe UI", 22, "bold"), fg="#e8e8ff", bg="#101018")
label.pack(expand=True)
tk.Button(root, text="Test button").pack(pady=12)
root.after(600000, root.destroy)
root.mainloop()
