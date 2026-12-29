#!/usr/bin/env python3
"""Measure how much of MSLOAD's private boot stack is used, with the QEMU debugger."""
import re, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from vm import VM

def measure(image, port=12399):
    size = int(re.search(r"Mystacks\s+dw\s+(\d+)", (Path(__file__).parent.parent / "src/dos/BIOS/MSLOAD.ASM").read_text("latin1")).group(1)) * 2
    with tempfile.NamedTemporaryFile("w", suffix=".gdb") as g:
        # Stop 1: loader entry. Stop 2: jump to IO.SYS proper, still on the loader's stack.
        g.write(f"set pagination off\nset confirm off\nset architecture i8086\ntarget remote :{port}\nhbreak *0x700\ncontinue\n"
                "delete\nstepi\nhbreak *0x700\ncontinue\nprintf \"SS=%x SP=%x\\n\",$ss,$sp\n"
                f"dump binary memory {g.name}.bin ($ss*16) ($ss*16+{size + 5})\ndump binary memory {g.name}.low ($ss*16-256) ($ss*16)\nquit\n"); g.flush()
        with VM(image, accel="tcg", extra=("-S", "-gdb", f"tcp:127.0.0.1:{port}")):
            o = subprocess.run(["gdb", "-q", "-batch", "-x", g.name], capture_output=True, text=True, timeout=40).stdout
        b = Path(g.name + ".bin"); low = Path(g.name + ".low"); d = b.read_bytes(); l = low.read_bytes(); b.unlink(); low.unlink()
    # The stack starts out as zeros at offset 5.
    head_ok = d[:1] == b"\xe9"; st = d[5:]; first = next((i for i, x in enumerate(st) if x), size)
    return dict(where=re.search(r"SS=.*", o).group(0), size=size, used=size - first, header_intact=head_ok, header=d[:5].hex(), below=l[-32:].hex())

if __name__ == "__main__": print(measure(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent.parent / "build/anachron.img"))
