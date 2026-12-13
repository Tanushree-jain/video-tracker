"""Video tracker: add your own subjects, set a deadline, get a daily target.
Run:  python video_tracker.py
Your data is saved in the VideoTracker folder inside your AppData (Windows)
or home folder, so closing or restarting never erases it."""
import csv
import math
import os
import sqlite3
import sys
import tkinter as tk
try:
    import winreg  # Windows only
except ImportError:
    winreg = None
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

DATA_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "VideoTracker"
DATA_DIR.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DATA_DIR / "video_tracker.db")
with db:
    db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS subjects(id INTEGER PRIMARY KEY AUTOINCREMENT,"
               " name TEXT, total INTEGER, done INTEGER DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS daily(day TEXT, subject_id INTEGER, start INTEGER,"
               " done INTEGER, PRIMARY KEY(day, subject_id))")


def parse_date(text):
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass
    return None


def get_deadline():
    row = db.execute("SELECT value FROM settings WHERE key='deadline'").fetchone()
    return date.fromisoformat(row[0]) if row else None


def set_deadline(d):
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES('deadline', ?)", (d.isoformat(),))


def days_left():
    d = get_deadline()
    return max((d - date.today()).days + 1, 1) if d else 1  # counts today


def status(sid):
    """Return (name, total, done, today's goal, per day from tomorrow)."""
    _, name, total, done = db.execute("SELECT * FROM subjects WHERE id=?", (sid,)).fetchone()
    today = date.today().isoformat()
    with db:
        db.execute("INSERT OR IGNORE INTO daily VALUES(?,?,?,?)", (today, sid, done, done))
    start = db.execute("SELECT start FROM daily WHERE day=? AND subject_id=?", (today, sid)).fetchone()[0]
    days = days_left()
    goal = min(total, start + math.ceil((total - start) / days))
    # Everything left after today's goal (or after what you already did) is shared over the later days
    later = math.ceil((total - max(done, goal)) / max(days - 1, 1))
    return name, total, done, goal, later


def save_done(sid, value, starting_point=False):
    total = db.execute("SELECT total FROM subjects WHERE id=?", (sid,)).fetchone()[0]
    value = max(0, min(total, value))
    status(sid)  # makes sure today's row exists
    today = date.today().isoformat()
    with db:
        db.execute("UPDATE subjects SET done=? WHERE id=?", (value, sid))
        db.execute("UPDATE daily SET done=? WHERE day=? AND subject_id=?", (value, today, sid))
        if starting_point:
            db.execute("UPDATE daily SET start=? WHERE day=? AND subject_id=?", (value, today, sid))


def add_subject(name, total, watched):
    with db:
        sid = db.execute("INSERT INTO subjects(name, total) VALUES(?,?)", (name, total)).lastrowid
    save_done(sid, watched, starting_point=True)


def edit_subject(sid, name, total):
    with db:
        db.execute("UPDATE subjects SET name=?, total=? WHERE id=?", (name, total, sid))
    save_done(sid, db.execute("SELECT done FROM subjects WHERE id=?", (sid,)).fetchone()[0])


def reset_subject(sid):
    with db:
        db.execute("UPDATE subjects SET done=0 WHERE id=?", (sid,))
        db.execute("DELETE FROM daily WHERE subject_id=?", (sid,))


def delete_subject(sid):
    reset_subject(sid)
    with db:
        db.execute("DELETE FROM subjects WHERE id=?", (sid,))


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def can_autostart():
    return winreg is not None and getattr(sys, "frozen", False)  # only the built .exe


def autostart_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "VideoTracker")
            return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "VideoTracker", 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, "VideoTracker")
            except OSError:
                pass


# ---- UI ----
root = tk.Tk()
root.title("Video tracker")
root.geometry("520x680")
try:  # window icon (works on Windows, also inside the built .exe)
    root.iconbitmap(str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "icon.ico"))
except tk.TclError:
    pass


def ask_fields(title, fields):
    """Small form. fields = [(label, starting text)]. Returns list of strings or None."""
    win = tk.Toplevel(root)
    win.title(title)
    win.transient(root)
    win.grab_set()
    entries, result = [], []
    for i, (label, initial) in enumerate(fields):
        ttk.Label(win, text=label).grid(row=i, column=0, padx=10, pady=6, sticky="w")
        e = ttk.Entry(win, width=24)
        e.insert(0, initial)
        e.grid(row=i, column=1, padx=10)
        entries.append(e)

    def ok(_=None):
        result.extend(e.get().strip() for e in entries)
        win.destroy()

    ttk.Button(win, text="OK", command=ok).grid(row=len(fields), column=1, pady=10, sticky="e", padx=10)
    entries[0].focus()
    win.bind("<Return>", ok)
    root.wait_window(win)
    return result or None


def whole(text, low=0):
    try:
        n = int(text)
        return n if n >= low else None
    except ValueError:
        return None


def error(msg):
    messagebox.showerror("Video tracker", msg)


def change_deadline():
    cur = get_deadline()
    r = ask_fields("Deadline", [("Deadline (DD-MM-YYYY)", cur.strftime("%d-%m-%Y") if cur
                                 else (date.today() + timedelta(days=30)).strftime("%d-%m-%Y"))])
    if r:
        d = parse_date(r[0])
        if d is None:
            error("Type the date like 29-12-2026.")
        else:
            set_deadline(d)
    refresh()


def new_subject():
    r = ask_fields("Add subject", [("Subject name", ""), ("Total videos", ""), ("Already watched", "0")])
    if not r:
        return
    total, watched = whole(r[1], 1), whole(r[2])
    if not r[0] or total is None or watched is None:
        error("Add a name, total videos (1 or more) and how many you have already watched.")
        return
    add_subject(r[0], total, watched)
    refresh()


def change_subject(sid):
    name, total, *_ = status(sid)
    r = ask_fields("Edit subject", [("Subject name", name), ("Total videos", str(total))])
    if not r:
        return
    t = whole(r[1], 1)
    if not r[0] or t is None:
        error("Add a name and a total of 1 or more.")
        return
    edit_subject(sid, r[0], t)
    refresh()


def typed(sid, entry, starting_point=False):
    n = whole(entry.get())
    if n is None:
        error("Type a whole number, for example 12.")
        return
    save_done(sid, n, starting_point)
    refresh()


def do_reset(sid):
    if messagebox.askyesno("Reset", f"Set {status(sid)[0]} back to 0 videos and clear its history?"):
        reset_subject(sid)
        refresh()


def do_delete(sid):
    if messagebox.askyesno("Delete", f"Delete {status(sid)[0]} completely?"):
        delete_subject(sid)
        refresh()


def reset_all():
    if messagebox.askyesno("Reset all", "Set every subject back to 0 videos and clear all history?"):
        for (sid,) in db.execute("SELECT id FROM subjects").fetchall():
            reset_subject(sid)
        refresh()


def export():
    path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="my_progress.csv",
                                        filetypes=[("CSV (opens in Excel)", "*.csv")])
    if not path:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["Date", "Subject", "Watched that day", "Total done", "Total videos", "Percent"])
        for day, name, start, done, total in db.execute(
                "SELECT d.day, s.name, d.start, d.done, s.total FROM daily d"
                " JOIN subjects s ON s.id=d.subject_id ORDER BY d.day, s.name"):
            out.writerow([day, name, done - start, done, total, round(done * 100 / total, 1)])
    messagebox.showinfo("Video tracker", "Progress exported.")


header = ttk.Label(root, font=("Segoe UI", 13, "bold"), padding=8)
header.pack()
bar_row = ttk.Frame(root)
bar_row.pack(pady=4)
for text, cmd in [("Add subject", new_subject), ("Change deadline", change_deadline),
                  ("Export CSV", export), ("Reset all", reset_all)]:
    ttk.Button(bar_row, text=text, command=cmd).pack(side="left", padx=3)

if can_autostart():
    auto = tk.BooleanVar(value=autostart_on())
    if auto.get():
        set_autostart(True)  # keeps it working if the .exe was moved
    ttk.Checkbutton(root, text="Open Video Tracker when Windows starts", variable=auto,
                    command=lambda: set_autostart(auto.get())).pack()

holder = ttk.Frame(root)
holder.pack(fill="both", expand=True, pady=6)
canvas = tk.Canvas(holder, highlightthickness=0)
scroll = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
cards = ttk.Frame(canvas)
cards.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
canvas.create_window((0, 0), window=cards, anchor="nw")
canvas.configure(yscrollcommand=scroll.set)
canvas.pack(side="left", fill="both", expand=True)
scroll.pack(side="right", fill="y")
canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))


def refresh():
    for w in cards.winfo_children():
        w.destroy()
    ids = [r[0] for r in db.execute("SELECT id FROM subjects ORDER BY id")]
    total_all = done_all = 0
    if not ids:
        ttk.Label(cards, text="No subjects yet.\nPress Add subject to start.", padding=30).pack()
    for sid in ids:
        name, total, done, goal, later = status(sid)
        total_all, done_all = total_all + total, done_all + done
        box = ttk.LabelFrame(cards, text=name, padding=10)
        box.pack(fill="x", padx=10, pady=4)
        need = max(goal - done, 0)
        today_text = (f"Today: reach video {goal} ({need} left)" if need
                      else "Today's target done" if done < total else "All done!")
        ttk.Label(box, justify="left", text=f"{done} / {total} done  ({done * 100 / total:.1f}%)\n"
                  f"{today_text}\nFrom tomorrow: {later} per day").grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Progressbar(box, length=420, maximum=total, value=done).grid(row=1, column=0, columnspan=4, pady=6)
        tick = ttk.Button(box, text=f"Completed till {goal}", command=lambda s=sid, g=goal: (save_done(s, g), refresh()))
        tick.grid(row=2, column=0, sticky="w")
        if not need:
            tick.state(["disabled"])
        entry = ttk.Entry(box, width=7)
        entry.insert(0, str(done))
        entry.grid(row=2, column=1)
        ttk.Button(box, text="Save number", command=lambda s=sid, e=entry: typed(s, e)).grid(row=2, column=2)
        ttk.Button(box, text="Set as starting point",
                   command=lambda s=sid, e=entry: typed(s, e, True)).grid(row=2, column=3)
        ttk.Button(box, text="Edit", command=lambda s=sid: change_subject(s)).grid(row=3, column=0, sticky="w", pady=4)
        ttk.Button(box, text="Reset", command=lambda s=sid: do_reset(s)).grid(row=3, column=1, columnspan=2)
        ttk.Button(box, text="Delete", command=lambda s=sid: do_delete(s)).grid(row=3, column=3, sticky="e")
    d = get_deadline()
    pct = f"{done_all * 100 / total_all:.1f}%" if total_all else "0%"
    left = f"{days_left()} days left to {d.strftime('%d %b %Y')}" if d else "No deadline set"
    header["text"] = f"Overall {pct} ({done_all}/{total_all}) | {left}"


def new_day_check():  # picks up a new day if the app is left open overnight
    if date.today().isoformat() != new_day_check.day:
        new_day_check.day = date.today().isoformat()
        refresh()
    root.after(60000, new_day_check)


new_day_check.day = date.today().isoformat()
if get_deadline() is None:
    root.after(300, change_deadline)
refresh()
new_day_check()
root.mainloop()