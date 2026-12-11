import tkinter as tk
from tkinter import messagebox
import subprocess, os

PATH = r"C:\Program Files (x86)\Kollmorgen\Kollmorgen WorkBench 2.12.0.8547\WorkBench.exe"

def open_kollmorgen():
    print("clic reçu")
    try:
        subprocess.Popen([PATH], cwd=os.path.dirname(PATH))
    except Exception as e:
        messagebox.showerror("Erreur", str(e))

root = tk.Tk()
tk.Button(root, text="Ouvrir Kollmorgen", command=open_kollmorgen).pack(padx=40, pady=40)
root.mainloop()