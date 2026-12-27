#!/usr/bin/env python3
"""prepare_disc.py stages a boot EXE that SYSTEM.CNF names differently."""

import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECTOR = 2352
LAYOUT = (0x80010008, 0x80010000, 0x800)


def exe(layout=LAYOUT) -> bytes:
    head = bytearray(2048)
    head[:8] = b"PS-X EXE"
    struct.pack_into("<4I", head, 0x10, layout[0], 0, layout[1], layout[2])
    return bytes(head) + b"\x5a" * layout[2]


def record(name: bytes, lba: int, size: int) -> bytes:
    n = 33 + len(name) + (1 - len(name) % 2)
    r = bytearray(n)
    r[0] = n
    struct.pack_into("<I", r, 2, lba)
    struct.pack_into(">I", r, 6, lba)
    struct.pack_into("<I", r, 10, size)
    struct.pack_into(">I", r, 14, size)
    r[32] = len(name)
    r[33 : 33 + len(name)] = name
    return bytes(r)


def disc(boot_line: bytes, exe_name: bytes, exe_bytes: bytes) -> bytes:
    user = [bytes(2048)] * 30
    pvd = bytearray(2048)
    pvd[:6] = b"\x01CD001"
    struct.pack_into("<I", pvd, 158, 22)
    struct.pack_into("<I", pvd, 166, 2048)
    user[16] = bytes(pvd)
    root = record(b"\0", 22, 2048) + record(b"\1", 22, 2048)
    root += record(b"SYSTEM.CNF;1", 23, len(boot_line))
    root += record(exe_name + b";1", 24, len(exe_bytes))
    user[22] = root.ljust(2048, b"\0")
    user[23] = boot_line.ljust(2048, b"\0")
    for i in range(0, len(exe_bytes), 2048):
        user[24 + i // 2048] = exe_bytes[i : i + 2048].ljust(2048, b"\0")
    sync = b"\0" + b"\xff" * 10 + b"\0"
    out = b""
    for lba, data in enumerate(user):
        m, s, f = (lba + 150) // 4500, (lba + 150) // 75 % 60, (lba + 150) % 75
        bcd = bytes(v // 10 << 4 | v % 10 for v in (m, s, f))
        out += (sync + bcd + b"\x02" + b"\0\0\x08\0" * 2 + data).ljust(SECTOR, b"\0")
    return out


def run(image: bytes, game: str) -> tuple[int, str, bytes | None]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "in.bin").write_bytes(image)
        (root / "game.toml").write_text(
            f'[game]\nid = "SLUS-00001"\n{game}'
            '[prepare_disc]\nout_dir = "out"\nbin_name = "game.bin"\n'
            'boot_exe = "SLUS_000.01"\n'
        )
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools" / "prepare_disc.py"),
             "--config", str(root / "game.toml"), "--project-root", str(root),
             str(root / "in.bin")],
            capture_output=True, text=True,
        )
        staged = root / "out" / "SLUS_000.01"
        return (proc.returncode, proc.stdout + proc.stderr,
                staged.read_bytes() if staged.is_file() else None)


LAYOUT_TOML = (
    'entry_pc = "0x80010008"\nload_address = "0x80010000"\ntext_size = "0x800"\n'
)
RENAMED = b"BOOT = cdrom:\\FAN.EXE;1\r\nTCB = 4\r\n"


def main() -> None:
    retail = disc(b"BOOT = cdrom:\\SLUS_000.01;1\r\n", b"SLUS_000.01", exe())
    rc, out, staged = run(retail, "")
    assert rc == 0 and staged == exe(), out

    rc, out, staged = run(disc(RENAMED, b"FAN.EXE", exe()), LAYOUT_TOML)
    assert rc == 0 and staged == exe(), out
    assert "SYSTEM.CNF boots FAN.EXE" in out, out

    other = exe((0x80020008, 0x80020000, 0x800))
    rc, out, staged = run(disc(RENAMED, b"FAN.EXE", other), LAYOUT_TOML)
    assert rc != 0 and staged is None and "not this game's executable" in out, out

    rc, out, staged = run(disc(RENAMED, b"FAN.EXE", exe()), "")
    assert rc != 0 and staged is None and "to check it against" in out, out

    rc, out, staged = run(disc(RENAMED, b"OTHER.EXE", exe()), LAYOUT_TOML)
    assert rc != 0 and staged is None and "missing SLUS_000.01" in out, out
    print("prepare_disc renamed boot EXE: ok")


if __name__ == "__main__":
    main()
