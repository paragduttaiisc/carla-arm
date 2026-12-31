"""Fix four crashes in the official CARLA 0.9.15 Linux server by changing a few bytes of its program. For x86 and ARM (box64).

    python patch_server.py /path/to/CARLA_0.9.15              # patch; the original is kept next to it as *.orig
    python patch_server.py /path/to/CARLA_0.9.15 --restore    # put the original back

It only accepts the official 0.9.15 program and checks every byte it replaces. Stop the server first.
Addresses are those of the running program; names are from CARLA's own debug symbols.
"""

import argparse
import hashlib
import os
import pathlib
import shutil
import struct

ORIGINAL_SHA256 = "1da989e4ff136e0658fdea421bc1da2b0e5cb018c6e767efc4f6129c21ab1a81"
CODE_OFFSET = 0x201000  # address minus file position, for code
TEXT_OFFSET = 0x200000  # the same for read-only data
SPARE = 0x6386680  # unused padding inside the code, where the added code goes

HEAP_LOCK, BUFFER_LOCK = 0x6E553B8, 0x6E55458
ARRAY_GROW, ARRAY_RESIZE = 0x27132A0, 0x277A800


def code(address: int, *parts: str | tuple[str, int]) -> bytes:
    """Machine code at an address. A (opcode, target) part is a jump or call to the target."""
    out = b""
    for part in parts:
        if isinstance(part, str):
            out += bytes.fromhex(part)
        else:
            opcode = bytes.fromhex(part[0])
            out += opcode + struct.pack("<i", part[1] - (address + len(out) + len(opcode) + 4))
    return out


def u32(value: int) -> str:
    return struct.pack("<I", value).hex()


def edits() -> list[tuple[int, bytes, bytes]]:
    """All changes as (file position, old bytes, new bytes)."""
    result: list[tuple[int, bytes, bytes]] = []

    def replace(address: int, old: bytes, new: bytes) -> None:
        assert len(new) <= len(old), hex(address)
        result.append((address - CODE_OFFSET, old, new + b"\x90" * (len(old) - len(new))))

    def add(address: int, new: bytes) -> None:
        result.append((address - CODE_OFFSET, b"\xcc" * len(new), new))

    # 1. Vulkan memory list, threads. Every GPU allocation looks up its memory block in one list without a lock, while
    # other threads add blocks. Growing the list moves it, so a reader can hit freed memory (crash in
    # FStagingManager::AcquireBuffer or FVulkanAllocation::BindImage). Reserve 65536 entries at first use: it never moves.
    reserve = SPARE
    add(reserve, code(reserve, "85f6", ("0f85", ARRAY_GROW), "be" + u32(0x10000), ("e9", ARRAY_RESIZE)))
    for call in (0x46B2907, 0x46B2AE7, 0x46B4C22):
        replace(call, code(call, ("e8", ARRAY_GROW)), code(call, ("e8", reserve)))
    # Buffers and images added blocks under two different locks. Use one lock for both.
    for operand in (0x46AB76C, 0x46AD074, 0x46B3895, 0x46B3F37, 0x46B3F90, 0x46B46CB, 0x46B4CFD):
        replace(operand, bytes.fromhex(u32(BUFFER_LOCK)), bytes.fromhex(u32(HEAP_LOCK)))

    # 2. Vulkan memory list, full. An allocation stores its position in 13 bits, so 8192 blocks at most, but
    # FMemoryManager::ReleaseFreedResources never gave the position of a freed buffer block back. After some 50 map
    # changes, new allocations used the wrong memory. Put the position on the list of free ones, as FreePage does.
    recycle = SPARE + 0x100
    add(
        recycle,
        code(
            recycle,
            "4d85f6 7422",  # no block freed: skip
            "49634678 488b4c2408 488b9128010000 488bb138010000 488934c2 48898138010000",
            "bf" + u32(HEAP_LOCK),
            ("e9", 0x46B394A),
        ),
    )
    replace(0x46B3945, code(0x46B3945, "bf" + u32(BUFFER_LOCK)), code(0x46B3945, ("e9", recycle)))
    # The same function took one block from each kind of buffer but freed only the last. Take one block per call.
    replace(0x46B38C0, bytes.fromhex("83c0ff8943084d89fe"), bytes.fromhex("ff4b084d89feeb7d"))

    # 3. -quality-level=Low. CARLA sets r.EarlyZPass after each map change, which rebuilds all render state while the map
    # is still loading (crash in FVulkanVertexInputStateInfo::Generate). Rename it to an unknown setting, which is ignored.
    old, new = "r.EarlyZPass 2".encode("utf-16le"), "q.EarlyZPass 2".encode("utf-16le")
    result.append((0xB15990 - TEXT_OFFSET, old, new))

    # 4. Town11, 12 and 13 put a sensor to sleep when its part of the map is not loaded. That moved the data stream out
    # of the sensor, and ASensor::EndPlay and running render tasks then used the empty stream. Copy the stream instead,
    # mark the sensor (unused byte 0x239), and do not close the stream of a marked sensor.
    end_play, sleep = SPARE + 0x380, SPARE + 0x3C0
    add(
        end_play,
        code(
            end_play,
            "4180bc243902000000",
            ("0f85", 0x27D0980),
            "498bb42440020000 4885f6",
            ("0f84", 0x27D0980),
            "4883c608",
            ("e9", 0x27D095A),
        ),
    )
    add(sleep, code(sleep, "4885c0 7405 f048ff4008 c6823902000001", ("e9", 0x273EBC5)))
    replace(0x27D094E, bytes.fromhex("498bb424400200004883c608"), code(0x27D094E, ("e9", end_play)))
    replace(0x273EBBB, bytes.fromhex("0f57c00f118240020000"), code(0x273EBBB, ("e9", sleep)))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("carla", type=pathlib.Path, help="CARLA folder, or the server program itself")
    parser.add_argument("--restore", action="store_true", help="put the original program back")
    args = parser.parse_args()
    given: pathlib.Path = args.carla
    program = given if given.is_file() else given / "CarlaUE4/Binaries/Linux/CarlaUE4-Linux-Shipping"
    backup = program.with_name(program.name + ".orig")

    if args.restore:
        if not backup.exists():
            raise SystemExit(f"No backup at {backup}")
        os.replace(backup, program)
        print("Original server restored.")
        return

    data = bytearray(program.read_bytes())
    if hashlib.sha256(data).hexdigest() != ORIGINAL_SHA256:
        if backup.exists():
            print("Already patched. To patch again with a newer version of this script, run with --restore first.")
            return
        raise SystemExit("This is not the official CARLA 0.9.15 Linux server. Nothing changed.")
    for position, old, new in edits():
        if data[position : position + len(old)] != old:
            raise SystemExit(f"Unexpected bytes at file position {position:#x}. Nothing changed.")
        data[position : position + len(old)] = new

    temporary = program.with_name(program.name + ".new")
    temporary.write_bytes(data)
    shutil.copymode(program, temporary)
    os.replace(program, backup)
    os.replace(temporary, program)
    print(f"Server patched. The original is {backup.name}.")


if __name__ == "__main__":
    main()
