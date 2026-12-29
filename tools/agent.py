#!/usr/bin/env python3
"""Host side of the in-guest agent (src/anachron/AGENT/AGENT.C): true results, or a clear reason why not."""
import socket, struct, sys, time
from collections import namedtuple
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from vm import VM

HOW = ["exit", "ctrl-c", "critical-error", "resident", "crashed", "killed", "timeout"]
ERR = {2: "file not found", 3: "path not found", 5: "access denied", 15: "invalid drive", 18: "no such file", 200: "command line too long (112 characters at most)",
       201: "disk full", 202: "directory list too long; use a narrower pattern", 255: "unknown request"}
CRC = []
for i in range(256):
    c = i << 8
    for _ in range(8): c = (c << 1 ^ 0x1021 if c & 0x8000 else c << 1) & 0xFFFF
    CRC.append(c)
def crc(b):
    c = 0xFFFF
    for x in b: c = (c << 8 & 0xFFFF) ^ CRC[c >> 8 ^ x]
    return c

class GuestError(Exception):
    def __init__(self, code, what): self.code = code; super().__init__(f"{what}: {ERR.get(code, f'DOS error {code}')}")
class LinkDown(Exception): pass

Result = namedtuple("Result", "code how output crash screen")
Entry = namedtuple("Entry", "name size dir attr mtime")

class Link:
    """The serial protocol. One request at a time."""
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX); self.s.connect(str(path)); self.buf = b""; self.seq = int(time.time() * 1000) & 0x7F

    def frame(self, timeout):
        """Next valid frame as (kind, seq, op, payload), or None."""
        end = time.time() + timeout
        while True:
            while (i := self.buf.find(b"\x01")) >= 0:
                self.buf = self.buf[i:]
                if len(self.buf) < 6: break
                n = self.buf[4] | self.buf[5] << 8
                if self.buf[1] not in b"RA" or n > 4096: self.buf = self.buf[1:]; continue
                if len(self.buf) < n + 8: break
                if crc(self.buf[1:n + 6]) != struct.unpack_from("<H", self.buf, n + 6)[0]: self.buf = self.buf[1:]; continue
                f = self.buf[:n + 6]; self.buf = self.buf[n + 8:]; return chr(f[1]), f[2], f[3], f[6:]
            left = end - time.time()
            if left <= 0: return None
            self.s.settimeout(left)
            try: b = self.s.recv(65536)
            except (TimeoutError, socket.timeout): return None
            except OSError as e: raise LinkDown(str(e))
            if not b: raise LinkDown("the virtual machine has gone")
            self.buf += b

    def post(self, op, payload=b"", wait=20):
        self.seq = (self.seq + 1) & 0xFF; self.last = b"Q" + bytes([self.seq]) + op.encode() + struct.pack("<H", len(payload)) + payload
        self.repeat(wait)
    def repeat(self, wait=20): self.s.settimeout(wait); self.s.sendall(b"\x01" + self.last + struct.pack("<H", crc(self.last)))

    def reply(self, timeout):
        """Reply to the last post, or None. Stale replies are dropped."""
        end = time.time() + timeout
        while (f := self.frame(max(0, end - time.time()))):
            if f[0] == "R" and f[1] == self.seq: return f
        return None

    def ask(self, op, payload=b"", what="", tries=4, timeout=3):
        self.post(op, payload)
        for _ in range(tries):
            if (f := self.reply(timeout)):
                if f[2]: raise GuestError(f[2], what or op)
                return f[3]
            self.repeat()
        raise LinkDown(f"no answer to {what or op}")

class Agent:
    """Work inside a running VM. `vm` needs qmp(), screen() and type(); see vm.py."""
    def __init__(self, vm, com=None, timeout=30):
        self.vm = vm; self.link = Link(com or f"{vm.dir.name}/com1"); self.hello(timeout)

    KEEP = 48 * 1024        # longest output returned whole is twice this

    def hello(self, timeout=30):
        """Wait until the guest agent answers. The zeros complete, and so discard, any half-received request."""
        end = time.time() + timeout; n = 0; mine = set()
        while time.time() < end:
            try:
                self.link.s.settimeout(0.3); self.link.s.sendall(bytes(4110 if n % 8 == 4 else 16)); n += 1
                self.link.post("H", wait=0.3); mine.add(self.link.seq)
            except TimeoutError: pass       # its input is full: the guest is not reading yet
            stop = time.time() + 0.3
            while (f := self.link.frame(max(0, stop - time.time()))):
                if f[0] == "R" and f[1] in mine and f[3].startswith(b"ANACHRON-AGENT"): return
        raise LinkDown(f"the guest agent did not answer in {timeout}s; screen:\n{self.vm.screen()}")

    def read(self, path, limit=None, start=0):
        out = b""; p = path.encode("cp437") + b"\0"
        while limit is None or len(out) < limit:
            b = self.link.ask("R", p + struct.pack("<iH", start + len(out), 4096), f"read {path}"); out += b
            if len(b) < 4096: break
        return out[:limit]
    def write(self, path, data):
        p = path.encode("cp437") + b"\0"; room = 4096 - len(p) - 4
        for i in range(0, max(1, len(data)), room): self.link.ask("W", p + struct.pack("<i", i) + data[i:i + room], f"write {path}")
    def list(self, pattern):
        b = self.link.ask("L", pattern.encode("cp437"), f"list {pattern}"); r = []
        while b:
            n, _, b = b.partition(b"\0"); a, t, d, size = struct.unpack_from("<BHHi", b); b = b[9:]
            r.append(Entry(n.decode("cp437"), size, bool(a & 16), a, (d, t)))
        return [e for e in r if e.name not in (".", "..")]
    def delete(self, path): self.link.ask("D", path.encode("cp437"), f"delete {path}")
    def mkdir(self, path): self.link.ask("K", path.encode("cp437"), f"mkdir {path}")
    def cd(self, path=""): return self.link.ask("C", path.encode("cp437"), f"cd {path}").decode("cp437")

    def run(self, command, timeout=30, direct=False, keys=False):
        """Run a command. Always returns a Result; a hung program is stopped and reported, never waited for forever.
        LinkDown means the whole guest is stuck: call reset()."""
        self.link.post("X", bytes([(2 if direct else 0) | (1 if keys else 0)]) + command.encode("cp437"))
        f = self.link.reply(timeout); how = None; screen = ""
        if not f:
            screen = self.vm.screen(); how = "timeout"
            f = self.stop()
        if f[2]: raise GuestError(f[2], command)
        code, h, mode, size = struct.unpack_from("<hBBi", f[3]); crash = f[3][8:].decode("cp437").replace("\r", "")
        f = r"D:\TEMP\AGENT.OUT"; out = b""
        if size > 2 * self.KEEP: out = self.read(f, self.KEEP) + f"\r\n[... {size - 2 * self.KEEP} bytes left out; the whole output is in {f} ...]\r\n".encode() + self.read(f, start=size - self.KEEP)
        elif size: out = self.read(f)
        out = out.decode("cp437").replace("\r\n", "\n")
        if code < 0: raise GuestError(-code, f"start {command}")
        return Result(code, how or HOW[h], out, crash, screen)

    def script(self, text, args="", timeout=60):
        """Run an ASH script: long lines, IF/WHILE/FOR blocks, STRICT ON. See HELP in the shell."""
        self.write(r"D:\TEMP\AGENT.ASH", text.replace("\r\n", "\n").replace("\n", "\r\n").encode("cp437"))
        return self.run(rf"C:\ANACHRON\ASH.EXE D:\TEMP\AGENT.ASH {args}".strip(), timeout, direct=True)

    def stop(self):
        """Stop the running program: Ctrl-C first (works when it waits for input), then NMI (works even with interrupts off)."""
        for _ in range(3):
            self.vm.qmp("send-key", keys=[{"type": "qcode", "data": "ctrl"}, {"type": "qcode", "data": "c"}])
            if (f := self.link.reply(0.4)): return f
        for _ in range(60):          # an NMI is ignored while DOS is busy, so ask more than once
            self.vm.qmp("inject-nmi")
            if (f := self.link.reply(0.05)): return f
        raise LinkDown(f"the guest is stuck and must be reset; screen:\n{self.vm.screen()}")

    def trial(self, src, check="ver", timeout=20):
        """Install IO.SYS, MSDOS.SYS and COMMAND.COM from a guest directory on the other slot and start it once.
        Keeps it only if the agent comes up and `check` succeeds; otherwise the last good system is back when this returns.
        Returns (accepted, explanation)."""
        for c in (f"EPOCH INSTALL {src}", "EPOCH TRY"):
            r = self.run(c)
            if r.code: return False, f"{c} failed: {r.output}"
        try:
            self.reboot(timeout); r = self.run(check, timeout)
            if r.code == 0 and r.how == "exit":
                r = self.run("EPOCH OK"); return r.code == 0, r.output.strip()
            why = f"the new system started, but '{check}' ended with {r.how} {r.code}: {r.output.strip()}"
        except LinkDown as e: why = f"the new system did not come up: {e}"
        self.reset(timeout)
        return False, why

    def poweroff(self, wait=10):
        self.link.ask("P")
        end = time.time() + wait
        while time.time() < end:
            if self.vm.p.poll() is not None: return True
            time.sleep(0.02)
        return False
    def reboot(self, timeout=30): self.link.ask("B"); time.sleep(0.3); self.hello(timeout)
    def reset(self, timeout=30): self.vm.qmp("system_reset"); time.sleep(0.3); self.hello(timeout)
