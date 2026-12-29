#!/usr/bin/env python3
"""Drive an Anachron VM from the host: boot, type, read the text screen, screenshot, power off.

Disk writes go to a throw-away overlay unless persist=True, so a test can never damage an image.
"""
import json, os, socket, subprocess, tempfile, time
from pathlib import Path

MACHINE = "pc-i440fx-9.2"
SHIFT = dict(zip('!@#$%^&*()_+{}|:"<>?~', "1 2 3 4 5 6 7 8 9 0 minus equal bracket_left bracket_right backslash semicolon apostrophe comma dot slash grave_accent".split()))
PLAIN = {" ": "spc", "\n": "ret", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right", "\\": "backslash", ";": "semicolon",
         "'": "apostrophe", ",": "comma", ".": "dot", "/": "slash", "`": "grave_accent", "\t": "tab", "\x1b": "esc", "\b": "backspace"}

class VM:
    def __init__(self, image, accel="kvm", mem=16, persist=False, floppy=None, extra=(), agent=False, fmt="raw"):
        self.dir = tempfile.TemporaryDirectory(prefix="anachron-"); d = self.dir.name
        self.serial = Path(d) / "serial.log"
        cmd = ["qemu-system-i386", "-M", MACHINE, "-accel", accel, "-cpu", "486" if accel == "tcg" else "pentium", "-m", str(mem),
               "-drive", f"file={image},format={fmt},if=ide,index=0,snapshot={'off' if persist else 'on'}",
               "-debugcon", f"file:{d}/debug.log", "-display", "none", "-vga", "std", "-nic", "none", "-rtc", "base=1989-01-02T12:00:00",
               *(("-chardev", f"socket,id=com1,path={d}/com1,server=on,wait=off", "-serial", "chardev:com1",
                  "-fw_cfg", "name=opt/anachron/agent,string=1") if agent else ("-serial", f"file:{self.serial}")), "-qmp", f"unix:{d}/qmp,server=on,wait=off", *extra]
        if floppy: cmd += ["-drive", f"file={floppy},format=raw,if=floppy,snapshot=on"]
        self.err = open(Path(d) / "err", "w+"); self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=self.err, stderr=self.err)
        for _ in range(100):
            try: self.s = socket.socket(socket.AF_UNIX); self.s.connect(f"{d}/qmp"); break
            except OSError:
                if self.p.poll() is not None: self.err.seek(0); raise RuntimeError("QEMU failed: " + self.err.read())
                time.sleep(0.05)
        self.s.settimeout(20); self.f = self.s.makefile("rw"); self.f.readline(); self.qmp("qmp_capabilities")

    def qmp(self, cmd, **args):
        self.f.write(json.dumps({"execute": cmd, "arguments": args}) + "\n"); self.f.flush()
        while True:
            r = json.loads(self.f.readline())
            if "error" in r: raise RuntimeError(f"{cmd}: {r['error']['desc']}")
            if "return" in r: return r["return"]

    def mem(self, addr, size):
        p = f"{self.dir.name}/mem"; self.qmp("pmemsave", val=addr, size=size, filename=p); return Path(p).read_bytes()

    def debug(self):
        """What the guest wrote to QEMU's debug port."""
        return (Path(self.dir.name) / "debug.log").read_text("latin1")

    def screen(self):
        """The 80x25 text screen as a string, read straight from video memory."""
        b = self.mem(0xB8000, 4000)[::2].decode("cp437").replace("\0", " ")
        return "\n".join(b[i:i + 80].rstrip() for i in range(0, 2000, 80)).rstrip()

    def type(self, text, delay=0.02):
        for c in text:
            keys = ["shift", SHIFT[c]] if c in SHIFT else ["shift", c.lower()] if c.isupper() else [PLAIN.get(c, c)]
            self.qmp("send-key", keys=[{"type": "qcode", "data": k} for k in keys], **{"hold-time": 10}); time.sleep(delay)

    def wait(self, text, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            s = self.screen()
            if (text(s) if callable(text) else text in s): return s
            time.sleep(0.03)
        raise TimeoutError(f"waited {timeout}s for {text!r}; screen was:\n{self.screen()}")

    def run(self, command, timeout=20):
        """Clear the screen, run a DOS command, return its output once the prompt is back."""
        self.type("cls\n"); self.wait(lambda s: s.strip() in ("C:\\>", "A:\\>"), 10)
        self.type(command + "\n")
        s = self.wait(lambda s: len(s.splitlines()) > 1 and command.upper() in s.upper() and s.splitlines()[-1].strip().endswith(">"), timeout)
        return "\n".join(l for l in s.splitlines()[1:-1] if not l.upper().endswith(">" + command.upper())).strip()

    def shot(self, path): self.qmp("screendump", filename=str(Path(path).resolve()), format="png")

    def close(self):
        if self.p.poll() is None:
            try: self.qmp("quit")
            except Exception: pass
            try: self.p.wait(5)
            except subprocess.TimeoutExpired: self.p.kill()
        self.err.close(); self.dir.cleanup()
    def __enter__(self): return self
    def __exit__(self, *a): self.close()
