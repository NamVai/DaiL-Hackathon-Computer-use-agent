"""Phantom Agent — native desktop application (Tkinter).

Runs *inside* the VM (or any OS with Python + tkinter). No browser, no droste.
Animated mascot + ChatGPT-style dialogue bar + voice (mic + TTS) and audio
controls. Talks to the local Phantom backend on :8000.
"""

import base64
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

import tkinter as tk
from tkinter import ttk

API = os.environ.get("PHANTOM_API", "http://127.0.0.1:8000")
BG, FG, RED, GRAY = "#0d0d0d", "#ffffff", "#d92323", "#7b7b7b"
QUIPS = {
    "idle": ("Waiting for the target.", "IDLE"),
    "think": ("Mapping the route...", "THINKING"),
    "tool": ("Executing — watch closely.", "ACTION"),
    "error": ("Whoa — missed that! Switching to Plan B!", "RETRY"),
    "safety": ("Hold up! Need your sign-off first.", "CONFIRM"),
    "done": ("Task complete. Show's over.", "DONE"),
}


def api_get(path):
    try:
        with urllib.request.urlopen(API + path, timeout=4) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def api_post(path, payload=None, raw=None, content_type="application/json"):
    try:
        data = raw if raw is not None else (json.dumps(payload).encode("utf-8") if payload is not None else b"")
        req = urllib.request.Request(API + path, data=data, method="POST")
        req.add_header("Content-Type", content_type)
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def chat_line_for(ev: dict) -> str | None:
    """User-facing chat line for a backend event.

    The chat only shows what the user cares about: the task they asked for,
    that it is in progress, and whether it completed / failed / stopped (or
    needs approval). Internal agent chatter (PLANNER / EXECUTOR / VERIFIER /
    REPLANNER / SENSOR / TOOL details) is hidden -> returns None.
    """
    tag = str(ev.get("tag") or ev.get("role") or "")
    data = ev.get("data") or {}
    if tag == "STATUS":
        st = str(data.get("status", "")).upper()
        if st == "SUCCESS":
            return "✔ Task complete"
        if st == "FAILURE":
            return "✖ Task failed — check HISTORY for details"
        if st == "STOPPED":
            return "■ Task stopped"
        return f"Status: {st or 'ended'}"
    if tag == "SAFETY":
        return "⚠ Needs your approval — press Approve or Deny"
    return None


class PhantomApp:
    def __init__(self, root):
        self.root = root
        root.title("Phantom Agent")
        root.geometry("600x740+0+0")
        root.configure(bg=BG)
        self.state = "idle"
        self.seen = 0
        self.speaking = tk.BooleanVar(value=False)
        self.recording = False
        self.screen_img = None
        self._screen_busy = False
        self._tick = 0
        self.action_shots = []
        self._build()
        self.refresh_history()

    def _build(self):
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(top, text="PHANTOM AGENT", bg=BG, fg=FG, font=("TkDefaultFont", 18, "bold")).pack(side="left")
        tk.Button(top, text="STOP", bg=RED, fg=FG, relief="flat", padx=14, font=("TkDefaultFont", 11, "bold"), command=self.stop_task).pack(side="right", padx=(0, 8))
        self.status = tk.Label(top, text="● LIVE", bg=BG, fg="#7CFC9A", font=("TkFixedFont", 10, "bold"))
        self.status.pack(side="right")

        self.canvas = tk.Canvas(self.root, height=150, bg="#111111", highlightthickness=0)
        self.canvas.pack(fill="x", padx=14)

        self.bubble = tk.Label(self.root, text="Waiting for the target.\nIDLE", bg="#ffffff", fg="#111111",
                               font=("TkFixedFont", 11, "bold"), anchor="w", justify="left", padx=12, pady=8)
        self.bubble.pack(fill="x", padx=14, pady=(6, 8))

        self.metrics = tk.Label(self.root, text="STEP 0 · 0.0s · TOKENS 0/0 · $0.0000", bg=BG, fg="#ffb7b7",
                                font=("TkFixedFont", 9, "bold"), anchor="w")
        self.metrics.pack(fill="x", padx=16, pady=(0, 4))

        # Bottom controls are packed first (side="bottom") so the expanding notebook can
        # never push them off the window.
        opts = tk.Frame(self.root, bg=BG)
        opts.pack(side="bottom", fill="x", padx=14, pady=(0, 10))
        tk.Checkbutton(opts, text="Speak replies", variable=self.speaking, bg=BG, fg=GRAY,
                       selectcolor=BG, activebackground=BG, activeforeground=FG).pack(side="left")
        tk.Button(opts, text="Approve", bg="#163d16", fg="#9cff9c", relief="flat", command=self.approve).pack(side="left", padx=(10, 0))
        tk.Button(opts, text="Deny", bg="#3d1616", fg="#ff9c9c", relief="flat", command=self.deny).pack(side="left", padx=(6, 0))
        tk.Button(opts, text="Mute system audio", bg="#222222", fg=GRAY, relief="flat",
                  command=self.toggle_mute).pack(side="right")

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(side="bottom", fill="x", padx=14, pady=10)
        self.entry = tk.Entry(bar, bg="#151515", fg=FG, insertbackground=FG, font=("TkFixedFont", 12), relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=8)
        self.entry.bind("<Return>", lambda e: self.send())
        tk.Button(bar, text="SEND", bg=RED, fg=FG, relief="flat", padx=14, command=self.send).pack(side="left", padx=(8, 0))
        tk.Button(bar, text="■ STOP", bg="#b40000", fg=FG, relief="flat", padx=10,
                  font=("TkDefaultFont", 9, "bold"), command=self.stop_task).pack(side="left", padx=(6, 0))
        self.mic = tk.Button(bar, text="MIC", bg="#333333", fg=FG, relief="flat", padx=10, command=self.toggle_mic)
        self.mic.pack(side="left", padx=(6, 0))

        self.tabs = ttk.Notebook(self.root)
        self.tabs.pack(fill="both", expand=True, padx=14)

        chat_tab = tk.Frame(self.tabs, bg="#080808")
        chat_bar = tk.Frame(chat_tab, bg="#080808")
        chat_bar.pack(fill="x")
        tk.Button(chat_bar, text="CLEAR", bg="#2a2a2a", fg="#cccccc", relief="flat", padx=10,
                  command=self.clear_chat).pack(side="right", padx=4, pady=(4, 2))
        self.chat = tk.Text(chat_tab, bg="#080808", fg="#dddddd", font=("TkFixedFont", 10), wrap="word",
                            relief="flat", padx=10, pady=8, state="disabled")
        self.chat.pack(fill="both", expand=True)
        self.tabs.add(chat_tab, text="CHAT")

        act_tab = tk.Frame(self.tabs, bg="#080808")
        self.activity_caption = tk.Label(act_tab, text="No actions yet — send a task to watch it work.",
                                         bg="#080808", fg="#ffb7b7", font=("TkFixedFont", 9, "bold"), anchor="w")
        self.activity_caption.pack(fill="x", padx=6, pady=(4, 2))
        self.screen_label = tk.Label(act_tab, bg="#000000", fg=GRAY, text="(no screenshot yet)",
                                     font=("TkFixedFont", 10))
        self.screen_label.pack(fill="both", expand=True)
        scr_row = tk.Frame(act_tab, bg="#080808")
        scr_row.pack(fill="x")
        tk.Button(scr_row, text="SNAP (save to Desktop)", bg="#2a2a2a", fg="#cccccc", relief="flat", padx=10,
                  command=self.snap).pack(side="right", pady=(4, 2))
        self.activity_list = tk.Listbox(act_tab, height=5, bg="#101010", fg="#dddddd", font=("TkFixedFont", 9),
                                        selectbackground="#d92323", selectforeground="#ffffff", relief="flat",
                                        highlightthickness=0)
        self.activity_list.pack(fill="x", padx=4, pady=(0, 4))
        self.activity_list.bind("<<ListboxSelect>>", self._on_activity_select)
        self.tabs.add(act_tab, text="ACTIVITY")

        hist_tab = tk.Frame(self.tabs, bg="#080808")
        self.hist = tk.Text(hist_tab, bg="#080808", fg="#dddddd", font=("TkFixedFont", 10), wrap="word",
                            relief="flat", padx=10, pady=8, state="disabled")
        self.hist.pack(fill="both", expand=True)
        tk.Button(hist_tab, text="REFRESH", bg="#2a2a2a", fg="#cccccc", relief="flat", padx=10,
                  command=self.refresh_history).pack(anchor="e", pady=(0, 6))
        self.tabs.add(hist_tab, text="HISTORY")

    # ---- mascot animation ----
    def _draw_mascot(self):
        c = self.canvas
        c.delete("all")
        bob = int(4 * abs(((time.time() * 2) % 2) - 1))
        cx, cy = 280, 80 + bob
        color = {"error": "#ff5555", "done": "#7CFC9A", "safety": "#ffd24d"}.get(self.state, "#ffffff")
        c.create_polygon(cx - 46, cy + 30, cx + 46, cy + 30, cx + 52, cy + 50, cx - 52, cy + 50, fill=RED, outline="")
        c.create_oval(cx - 34, cy - 42, cx + 34, cy + 34, fill="#0d0d0d", outline=color, width=3)
        c.create_polygon(cx - 30, cy - 30, cx - 18, cy - 52, cx - 6, cy - 34, cx + 2, cy - 56,
                         cx + 10, cy - 34, cx + 22, cy - 52, cx + 30, cy - 30, fill="#0d0d0d", outline=color)
        if int(time.time() * 5) % 23 == 0:
            c.create_line(cx - 20, cy - 4, cx - 6, cy - 4, fill=color, width=3)
            c.create_line(cx + 6, cy - 4, cx + 20, cy - 4, fill=color, width=3)
        else:
            c.create_polygon(cx - 22, cy - 6, cx - 8, cy - 12, cx - 6, cy + 2, fill=color)
            c.create_polygon(cx + 22, cy - 6, cx + 8, cy - 12, cx + 6, cy + 2, fill=color)
        c.create_arc(cx - 14, cy + 2, cx + 14, cy + 22, start=200, extent=140, style="arc", outline=RED, width=3)

    def _animate(self):
        self._draw_mascot()
        self.root.after(90, self._animate)

    def set_state(self, state):
        self.state = state if state in QUIPS else "idle"
        text, label = QUIPS[self.state]
        self.bubble.config(text=f"{text}\n{label}")

    def _append(self, line):
        self.chat.config(state="normal")
        self.chat.insert("end", line + "\n")
        self.chat.see("end")
        self.chat.config(state="disabled")

    def clear_chat(self):
        try:
            self.chat.config(state="normal")
            self.chat.delete("1.0", "end")
            self.chat.config(state="disabled")
        except Exception:
            pass

    def _speak(self, text):
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not exe:
            return
        threading.Thread(target=lambda: subprocess.run([exe, text[:200]], capture_output=True), daemon=True).start()

    # ---- history / live screen (inside the VM) ----
    def refresh_history(self):
        data = api_get("/api/history?limit=25")
        if not data or not data.get("ok"):
            return
        rows = data.get("runs") or []
        lines = []
        for r in rows:
            lines.append(
                f"{str(r.get('status', '?')):7s} · {r.get('elapsed_s', 0)}s · "
                f"tok {r.get('prompt_tokens', 0)}/{r.get('completion_tokens', 0)} · "
                f"${float(r.get('est_cost_usd') or 0):.4f} · {r.get('steps', 0)} steps\n"
                f"   {str(r.get('task', ''))[:90]}"
            )
        text = "\n".join(lines) if lines else "No completed runs yet."
        try:
            self.hist.config(state="normal")
            self.hist.delete("1.0", "end")
            self.hist.insert("end", text + "\n")
            self.hist.config(state="disabled")
        except Exception:
            pass

    def refresh_screen(self):
        if self._screen_busy:
            return
        self._screen_busy = True

        def worker():
            img = None
            try:
                with urllib.request.urlopen(f"{API}/api/screen?ts={int(time.time() * 1000)}", timeout=6) as resp:
                    img = resp.read()
            except Exception:
                img = None
            try:
                self.root.after(0, lambda: self._show_screen(img))
            except Exception:
                self._screen_busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _show_shot(self, img_bytes):
        if not img_bytes:
            return
        try:
            img = tk.PhotoImage(data=base64.b64encode(img_bytes).decode("ascii"))
            if img.width() > 560:
                img = img.subsample(2, 2)
            self.screen_img = img
            self.screen_label.config(image=img, text="")
        except Exception as exc:
            self.screen_label.config(text=f"screenshot preview error: {exc}")

    def _show_screen(self, img_bytes):
        self._screen_busy = False
        if not img_bytes:
            return
        try:
            sel = self.activity_list.curselection()
        except Exception:
            sel = ()
        newest = len(self.action_shots) - 1
        if sel and int(sel[0]) != newest:
            return  # the user is inspecting an older action
        if newest >= 0:
            self.action_shots[newest] = img_bytes
        self._show_shot(img_bytes)

    # ---- visual activity log: one screenshot per action ----
    def _add_action(self, text):
        text = " ".join(str(text or "").split())
        if not text:
            return
        idx = len(self.action_shots)
        self.action_shots.append(None)
        try:
            self.activity_list.insert("end", f"{idx + 1}. {text[:90]}")
            self.activity_list.selection_clear(0, "end")
            self.activity_list.selection_set("end")
            self.activity_list.see("end")
        except Exception:
            pass
        try:
            self.activity_caption.config(text=f"▶ {idx + 1}. {text[:120]}")
        except Exception:
            pass
        threading.Thread(target=self._grab_shot, args=(idx,), daemon=True).start()

    def _grab_shot(self, idx):
        try:
            with urllib.request.urlopen(f"{API}/api/screen?ts={int(time.time() * 1000)}", timeout=6) as resp:
                data = resp.read()
            self.root.after(0, lambda: self._store_shot(idx, data))
        except Exception:
            pass

    def _store_shot(self, idx, data):
        if 0 <= idx < len(self.action_shots):
            self.action_shots[idx] = data
        try:
            sel = self.activity_list.curselection()
        except Exception:
            sel = ()
        if sel and int(sel[0]) == idx:
            self._show_shot(data)

    def _on_activity_select(self, _evt=None):
        try:
            sel = self.activity_list.curselection()
        except Exception:
            sel = ()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.action_shots) and self.action_shots[idx]:
            self._show_shot(self.action_shots[idx])
        try:
            self.activity_caption.config(text=f"⏪ {self.activity_list.get(idx)}")
        except Exception:
            pass

    def snap(self):
        def worker():
            try:
                urllib.request.urlopen(f"{API}/api/screen?save=1", timeout=8).read()
                self.root.after(0, lambda: self._append("✔ Screenshot saved to Desktop"))
            except Exception as exc:
                self.root.after(0, lambda: self._append(f"✖ Screenshot failed: {exc}"))
            self.refresh_screen()

        threading.Thread(target=worker, daemon=True).start()

    def _update_metrics(self, ev):
        d = ev.get("data") or {}
        try:
            self.metrics.config(
                text=(f"STEP {ev.get('step', 0)} · {float(ev.get('elapsed_s') or 0):.1f}s · "
                      f"TOKENS {ev.get('prompt_tokens', 0)}/{ev.get('completion_tokens', 0)} · "
                      f"${float(d.get('cost_usd') or 0):.4f}")
            )
        except Exception:
            pass

    def poll(self):
        data = api_get("/api/events")
        if data and data.get("ok"):
            events = data.get("events", [])
            if len(events) < self.seen:
                self.seen = 0
            for ev in events[self.seen:]:
                line = chat_line_for(ev)
                if line:
                    self._append(line)
                tag, d = ev.get("tag"), (ev.get("data") or {})
                if tag == "PLANNER":
                    self.set_state("think")
                elif tag == "EXECUTOR":
                    self.set_state("tool")
                    if d.get("status") == "ACTIVE":
                        self._add_action(ev.get("message", ""))
                elif tag == "REPLANNER":
                    self.set_state("error")
                elif tag == "SAFETY":
                    self.set_state("safety")
                elif tag == "STATUS":
                    st = d.get("status", "")
                    self.set_state("done" if st == "SUCCESS" else "error" if st == "FAILURE" else "idle")
                    if self.speaking.get():
                        self._speak(str(ev.get("message", "")))
                    self.refresh_history()
                    self.refresh_screen()
            if events:
                self._update_metrics(events[-1])
            self.seen = len(events)
        self._tick += 1
        try:
            on_screen_tab = self.tabs.index(self.tabs.select()) == 1
        except Exception:
            on_screen_tab = False
        if on_screen_tab and self._tick % 5 == 0:
            self.refresh_screen()
        if self._tick % 20 == 0:
            self.refresh_history()
        self.root.after(600, self.poll)

    def send(self):
        task = self.entry.get().strip()
        if not task:
            return
        self.entry.delete(0, "end")
        self._append("> " + task)
        res = api_post("/api/task", {"task": task})
        if res and not res.get("ok", True):
            self._append("✖ Error: " + str(res.get("error")))
        else:
            self._append("… working on it")
        self.set_state("think")

    def toggle_mic(self):
        if self.recording:
            return
        arecord = shutil.which("arecord")
        if not arecord:
            self._append("[VOICE] arecord not available")
            return
        self.recording = True
        self.mic.config(text="REC...")

        def worker():
            try:
                wav = tempfile.mktemp(suffix=".wav")
                subprocess.run([arecord, "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", "4", wav], capture_output=True)
                with open(wav, "rb") as fh:
                    raw = fh.read()
                res = api_post("/api/transcribe", raw=raw, content_type="audio/wav") or {}
                text = res.get("text")
                if text:
                    self.entry.delete(0, "end")
                    self.entry.insert(0, text)
                    self._append("[VOICE] " + text)
                else:
                    self._append("[VOICE] " + str(res.get("error", "transcription failed")))
            except Exception as exc:
                self._append("[VOICE] " + str(exc))
            finally:
                self.recording = False
                self.mic.config(text="MIC")

        threading.Thread(target=worker, daemon=True).start()

    def stop_task(self):
        api_post("/api/stop", {})
        self._append("■ Stopping…")
        self.set_state("idle")

    def approve(self):
        api_post("/api/confirm", {"approved": True})
        self._append("✔ Approved")

    def deny(self):
        api_post("/api/confirm", {"approved": False})
        self._append("✖ Denied")

    def toggle_mute(self):
        res = api_post("/api/audio/mute", {"mute": None}) or {}
        self._append("[AUDIO] " + ("muted/unmuted" if res.get("ok") else str(res.get("error"))))


def main():
    root = tk.Tk()
    app = PhantomApp(root)
    app._animate()
    app.poll()
    root.mainloop()


if __name__ == "__main__":
    main()
