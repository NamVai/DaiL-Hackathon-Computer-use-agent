"""Phantom Agent — native desktop application (Tkinter).

Runs *inside* the VM (or any OS with Python + tkinter). No browser, no droste.
Animated mascot + ChatGPT-style dialogue bar + voice (mic + TTS) and audio
controls. Talks to the local Phantom backend on :8000.
"""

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


class PhantomApp:
    def __init__(self, root):
        self.root = root
        root.title("Phantom Agent")
        root.geometry("560x780")
        root.configure(bg=BG)
        self.state = "idle"
        self.seen = 0
        self.speaking = tk.BooleanVar(value=False)
        self.recording = False
        self._build()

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

        self.chat = tk.Text(self.root, bg="#080808", fg="#dddddd", font=("TkFixedFont", 10), wrap="word",
                            relief="flat", padx=10, pady=8, state="disabled")
        self.chat.pack(fill="both", expand=True, padx=14)

        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=14, pady=10)
        self.entry = tk.Entry(bar, bg="#151515", fg=FG, insertbackground=FG, font=("TkFixedFont", 12), relief="flat")
        self.entry.pack(side="left", fill="x", expand=True, ipady=8)
        self.entry.bind("<Return>", lambda e: self.send())
        tk.Button(bar, text="SEND", bg=RED, fg=FG, relief="flat", padx=14, command=self.send).pack(side="left", padx=(8, 0))
        self.mic = tk.Button(bar, text="MIC", bg="#333333", fg=FG, relief="flat", padx=10, command=self.toggle_mic)
        self.mic.pack(side="left", padx=(6, 0))

        opts = tk.Frame(self.root, bg=BG)
        opts.pack(fill="x", padx=14, pady=(0, 10))
        tk.Checkbutton(opts, text="Speak replies", variable=self.speaking, bg=BG, fg=GRAY,
                       selectcolor=BG, activebackground=BG, activeforeground=FG).pack(side="left")
        tk.Button(opts, text="Approve", bg="#163d16", fg="#9cff9c", relief="flat", command=self.approve).pack(side="left", padx=(10, 0))
        tk.Button(opts, text="Deny", bg="#3d1616", fg="#ff9c9c", relief="flat", command=self.deny).pack(side="left", padx=(6, 0))
        tk.Button(opts, text="Mute system audio", bg="#222222", fg=GRAY, relief="flat",
                  command=self.toggle_mute).pack(side="right")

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

    def _speak(self, text):
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not exe:
            return
        threading.Thread(target=lambda: subprocess.run([exe, text[:200]], capture_output=True), daemon=True).start()

    def poll(self):
        data = api_get("/api/events")
        if data and data.get("ok"):
            events = data.get("events", [])
            if len(events) < self.seen:
                self.seen = 0
            for ev in events[self.seen:]:
                self._append(f"[{ev.get('role')}] {ev.get('message')}")
                tag, d = ev.get("tag"), (ev.get("data") or {})
                if tag == "PLANNER":
                    self.set_state("think")
                elif tag == "EXECUTOR":
                    self.set_state("tool")
                elif tag == "REPLANNER":
                    self.set_state("error")
                elif tag == "SAFETY":
                    self.set_state("safety")
                elif tag == "STATUS":
                    st = d.get("status", "")
                    self.set_state("done" if st == "SUCCESS" else "error" if st == "FAILURE" else "idle")
                    if self.speaking.get():
                        self._speak(str(ev.get("message", "")))
            self.seen = len(events)
        self.root.after(600, self.poll)

    def send(self):
        task = self.entry.get().strip()
        if not task:
            return
        self.entry.delete(0, "end")
        self._append("> " + task)
        res = api_post("/api/task", {"task": task})
        if res and not res.get("ok", True):
            self._append("[ERROR] " + str(res.get("error")))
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
        self._append("[STOP] requested")
        self.set_state("idle")

    def approve(self):
        api_post("/api/confirm", {"approved": True})
        self._append("[CONFIRM] approved")

    def deny(self):
        api_post("/api/confirm", {"approved": False})
        self._append("[CONFIRM] denied")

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
