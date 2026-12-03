"""Encode the .text of a linked RISC-V enclave for Rocket's U-mode ISR decoder."""
from pathlib import Path
import subprocess
import tempfile


def encode_text(data, key):
    if not 0 <= key <= 0xffffffff:
        raise ValueError("ISR requires a 32-bit key")
    output = bytearray()
    for_word = key.to_bytes(4, "little")
    while len(output) < len(data):
        pos = len(output)
        size = 4 if data[pos] & 3 == 3 else 2
        word = data[pos:pos + size]
        if len(word) != size:
            raise ValueError(f"Truncated instruction at .text offset {pos:#x}")
        output.extend(a ^ b for a, b in zip(word, for_word))
    return bytes(output)


def encode_elf(source, destination, key, objcopy):
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        section = Path(tmp) / "text"
        subprocess.run([objcopy, "--dump-section", f".text={section}", source, Path(tmp)/"raw.elf"],
                       check=True)
        section.write_bytes(encode_text(section.read_bytes(), key))
        subprocess.run([objcopy, "--update-section", f".text={section}", source, destination], check=True)
