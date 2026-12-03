"""Express the generated asynchronous boot ROM as a constant array for Vivado."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


WORDS = 8192
GEN_RHS = re.compile(
    r"^  (wire \[63:0\] _GEN_\d+|assign auto_in_d_bits_data) = "
    r"13'h([0-9a-f]+) == index \? 64'h([0-9a-f]+) : (64'h[0-9a-f]+|_GEN_\d+);"
)


def rom_bytes(build):
    soc = build / "work/vivado-risc-v"
    tree = soc / "workspace/rocket64b1/system-arty-a7-100t/Vivado.Rocket64b1.dts"
    with tempfile.TemporaryDirectory(dir=build) as tmp:
        binary = Path(tmp) / "bootrom.bin"
        subprocess.run([soc / "workspace/gcc/riscv/bin/riscv64-unknown-elf-objcopy",
                        "-O", "binary", build / "out/bootrom.elf", binary], check=True)
        data = binary.read_bytes() + subprocess.check_output(["dtc", "-q", "-I", "dts", "-O", "dtb", tree])
    if len(data) > WORDS * 8:
        raise ValueError("Boot ROM and device tree exceed the Arty ROM capacity")
    return data.ljust(WORDS * 8, b"\0")


def inferred_rom(rtl, data):
    start = rtl.index("module TLROM(")
    end = rtl.index("endmodule", start)
    body = rtl[start:end]
    if "wire [12:0] index = auto_in_a_bits_address[15:3];" not in body:
        raise ValueError("Unexpected Rocket boot ROM address decoding")
    words = [int.from_bytes(data[i:i+8], "little") for i in range(0, len(data), 8)]
    lines = []
    address = 1
    for line in body.splitlines(keepends=True):
        match = GEN_RHS.match(line)
        if not match:
            if "_GEN_" in line or "assign auto_in_d_bits_data " in line:
                raise ValueError("Unrecognized Rocket boot ROM lookup")
            lines.append(line)
            continue
        dest, index, value, fallback = match.groups()
        last = address == WORDS - 1
        expected_dest = "assign auto_in_d_bits_data" if last else f"wire [63:0] _GEN_{address}"
        expected_fallback = f"_GEN_{address-1}" if address > 1 else f"64'h{words[0]:x}"
        if (address >= WORDS or int(index, 16) != address or int(value, 16) != words[address]
                or dest != expected_dest or fallback != expected_fallback):
            raise ValueError(f"Generated RTL disagrees with the boot ROM at word {address}")
        if address == 1:
            lines.append('  (* rom_style = "distributed" *) reg [63:0] boot_words [0:8191];\n  initial begin\n')
            lines.extend(f"    boot_words[{i}] = 64'h{word:016x};\n" for i, word in enumerate(words))
            lines.append("  end\n")
        if last:
            lines.append("  assign auto_in_d_bits_data = boot_words[index];\n")
        address += 1
    if address != WORDS:
        raise ValueError("Incomplete generated boot ROM")
    return rtl[:start] + "".join(lines) + rtl[end:]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--original", action="store_true")
    args = parser.parse_args()
    build = args.build.resolve()
    name = "system-arty-a7-100t.v"
    original = (build / "out" / name).read_text()
    compact = inferred_rom(original, rom_bytes(build))
    output = build / "synthesis" / name
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / name
        staged.write_text(original if args.original else compact)
        staged.replace(output)
    print(f"Validated all {WORDS} boot ROM words against Rocket RTL and the linked ROM plus device tree")
