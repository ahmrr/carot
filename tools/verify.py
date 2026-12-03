#!/usr/bin/env python3
"""Verify the packaged board image, firmware ABI, randomized enclave and routed design."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import struct
import subprocess
import tarfile
import tempfile
import uuid

from build import ASSETS
from rom import rom_bytes
from sources import ROOT, revisions
from sdimage import ROOT_UUID


def check(condition, message):
    if not condition:
        raise ValueError(message)


def elf_sections(data):
    check(data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", data, 18)[0] == 243,
          "Expected a little-endian 64-bit RISC-V ELF")
    offset = struct.unpack_from("<Q", data, 40)[0]
    size, count, names_idx = struct.unpack_from("<HHH", data, 58)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, offset + i*size) for i in range(count)]
    table = sections[names_idx]
    names = data[table[4]:table[4]+table[5]]
    return {names[sh[0]:names.index(0, sh[0])].decode(): data[sh[4]:sh[4]+sh[5]]
            for sh in sections if sh[1] != 8}


def package_files(archive):
    with archive.open("rb") as stream:
        header = stream.read(16000)
        match = re.search(rb'(?m)^skip="(\d+)"$', header)
        check(match is not None, "Invalid Makeself header")
        check(b'script="./can-runner"' in header and b'scriptargs="can eyrie-rt loader.bin"' in header,
              "Unexpected enclave launcher")
        stream.seek(0)
        for _ in range(int(match.group(1))):
            stream.readline()
        with tarfile.open(fileobj=io.BytesIO(stream.read()), mode="r:*") as tar:
            return {(m.name[2:] if m.name.startswith("./") else m.name): tar.extractfile(m).read()
                    for m in tar if m.isfile()}


def verify_can_flow(build):
    with tempfile.TemporaryDirectory(dir=build) as temp:
        obj = Path(temp) / "can.o"
        test = Path(temp) / "can-flow"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-Dmain=carot_can_main",
                        "-I", ROOT / "upstream/keystone/sdk/include", "-c", ROOT / "apps/can/can.c", "-o", obj], check=True)
        subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", ROOT / "tests/can_flow.c", obj,
                        "-Wl,--wrap=read,--wrap=write,--wrap=openat", "-lm", "-o", test], check=True)
        subprocess.run([test], check=True)


def verify_enclave(build):
    verify_can_flow(build)
    pkg = package_files(build / "out/can.ke")
    check(set(pkg) == {"can", "can-runner", "eyrie-rt", "loader.bin", ".options_log"},
          "Unexpected enclave archive contents")
    check(pkg["loader.bin"] and elf_sections(pkg["can-runner"]) and elf_sections(pkg["eyrie-rt"]),
          "Missing enclave runtime or runner")
    check(b"DRIVERS" in pkg[".options_log"], "The runtime's hardware drivers must be enabled")
    plain = elf_sections((build / "work/can-build/can").read_bytes())
    protected = elf_sections(pkg["can"])
    check(set(plain) == set(protected), "Encoder changed the ELF section table")
    for name in plain.keys() - {".text"}:
        check(plain[name] == protected[name], f"Encoder altered {name}")
    # Independently decode the package using the Rocket IBuf's length test after XOR.
    encoded = protected[".text"]
    key = int((ROOT / "config/isr-key").read_text(), 0)
    decoded = bytearray()
    lengths = set()
    while len(decoded) < len(encoded):
        start = len(decoded)
        width = 4 if ((encoded[start] ^ key) & 3) == 3 else 2
        check(start + width <= len(encoded), "Partial encoded instruction")
        word = int.from_bytes(encoded[start:start+width], "little")
        decoded.extend((word ^ (key & ((1 << (8*width))-1))).to_bytes(width, "little"))
        lengths.add(width)
    check(decoded == plain[".text"] and lengths == {2, 4}, "Encoded program does not match its linked ELF")
    print("Enclave package, runtime, runner and RV64/RVC instruction round trip passed")


def verify_software(build):
    out = build / "out"
    elf_sections((out/"boot.elf").read_bytes())
    syms = subprocess.check_output(["nm", "--defined-only", out/"boot.elf"], text=True)
    for name in ["sm_init", "sm_copy_key", "fdt_init_pmp_devices", "sbi_sm_enable_isr", "sbi_sm_set_isr_key"]:
        check(" " + name + "\n" in syms, f"Missing firmware symbol {name}")
    module = (out/"keystone-driver.ko").read_bytes()
    elf_sections(module)
    release = re.search(rb'vermagic=([^ \x00]+)', module)
    kernel = (out/"Image").read_bytes()
    check(release and b"Linux version " + release.group(1) + b" " in kernel, "Linux/module release mismatch")
    check(kernel[48:53] == b"RISCV", "Invalid RISC-V Linux image")
    print("Keystone/OpenSBI ABI and Linux module vermagic passed", release.group(1).decode())
    verify_enclave(build)


def image_file(image, offset, name):
    opts = ["-o", str(offset)]
    ino = subprocess.check_output(["ifind", *opts, "-n", name, image], text=True).strip()
    check(ino.isdigit(), f"Missing {name} in {image}")
    return subprocess.check_output(["icat", *opts, image, ino])


def verify_image(build):
    out = build / "out"
    img = out / "carot-sd.img"
    with img.open("rb") as stream:
        mbr = stream.read(512)
        check(mbr[510:] == b"\x55\xaa" and mbr[446] == 128 and mbr[450] == 14 and mbr[466] == 131,
              "Unexpected SD partition layout")
        boot = struct.unpack_from("<I", mbr, 454)[0]
        root = struct.unpack_from("<I", mbr, 470)[0]
        stream.seek(root*512 + 1024 + 104)
        check(str(uuid.UUID(bytes=stream.read(16))) == ROOT_UUID, "Unexpected root UUID")
    for off, path, name in [(boot, "/boot.elf", "boot.elf"), (boot, "/extlinux/image-v6.7.4", "Image"),
                            (root, "/opt/carot/keystone-driver.ko", "keystone-driver.ko"),
                            (root, "/opt/carot/can.ke", "can.ke")]:
        check(image_file(img, off, path) == (out/name).read_bytes(), f"SD copy differs: {path}")
    check(hashlib.sha256(image_file(img, boot, "/extlinux/initrd-v6.7.4.img")).hexdigest() == ASSETS["initrd"][1],
          "SD initrd differs")
    check(ROOT_UUID.encode() in image_file(img, boot, "/extlinux/extlinux.conf"), "Boot menu UUID mismatch")
    print("SD partition table, root UUID, boot files, kernel module and enclave package passed")


def configuration_payload(bit_path):
    bit = bit_path.read_bytes()
    pos = 2 + int.from_bytes(bit[:2], "big")
    check(bit[pos:pos+2] == b"\x00\x01", "Invalid Xilinx bitstream header")
    pos += 2
    fields = {}
    for tag in b"abcd":
        check(bit[pos] == tag, "Invalid Xilinx bitstream metadata")
        size = int.from_bytes(bit[pos+1:pos+3], "big")
        fields[tag] = bit[pos+3:pos+3+size].rstrip(b"\x00")
        pos += 3 + size
    check(fields[ord("b")] == b"7a100tcsg324", "Bitstream targets the wrong FPGA")
    check(bit[pos:pos+1] == b"e", "Missing FPGA configuration data")
    size = int.from_bytes(bit[pos+1:pos+5], "big")
    payload = memoryview(bit)[pos+5:]
    check(size == len(payload) and 0 < size <= 16*1024*1024, "Invalid flash payload size")
    return payload


def verify_flash(bit_path, mcs_path):
    payload = configuration_payload(bit_path)
    base, written, ended = 0, 0, False
    with mcs_path.open() as stream:
        for line in stream:
            check(not ended and line.startswith(":"), "Invalid MCS record")
            record = bytes.fromhex(line[1:])
            check(len(record) >= 5 and len(record) == record[0]+5 and sum(record) % 256 == 0,
                  "MCS checksum error")
            address = int.from_bytes(record[1:3], "big")
            kind, data = record[3], record[4:-1]
            if kind == 0:
                check(base + address == written and payload[written:written+len(data)] == data,
                      "MCS contents differ from the bitstream")
                written += len(data)
            elif kind in (2, 4):
                check(address == 0 and len(data) == 2, "Invalid MCS base address")
                base = int.from_bytes(data, "big") << (4 if kind == 2 else 16)
            else:
                check(kind == 1 and address == 0 and not data, "Unexpected MCS record type")
                ended = True
    check(ended and written == len(payload), "Incomplete flash image")


def verify_archive(build):
    out = build / "out"
    expected = {
        "system-arty-a7-100t.v": "be282ac801725ea700eca88b70ced2ca6a39927f02b076128b1d97b90605ab3e",
        "rocket.vhdl": "f7f435fdeecfe4679918b8dbf1ee2f40d3f148c42ebd2e1ecb59441675084c18",
        "system-arty-a7-100t.dts": "117786e58bef25babdce13519e2ae08dacae8ef2946795503bab68ab329b5d9b",
        "carot.mcs": "b8e1395126bbc781f2d648d80fdf85f252f4c1f04653b9e04ed4ca7ab90edd56",
    }
    for name, digest in expected.items():
        check(hashlib.sha256((out/name).read_bytes()).hexdigest() == digest, f"{name} differs from December 2024")
    code = elf_sections((out/"bootrom.elf").read_bytes())[".text"]
    check(hashlib.sha256(code).hexdigest() == "0e5576f3f956a3c82b6a527e7776e7649eddb76dea461a44860f6ff2b1ceaa9a",
          "Boot ROM executable section differs from December 2024")
    chip = configuration_payload(out/"carot.bit")
    check(hashlib.sha256(chip).hexdigest() == "31edd5a3652bbe67330911ebbffa4b721aa30892405e8c24b03bfc871c8353c5",
          "FPGA configuration payload differs from December 2024")
    print("Rocket RTL, board DTS, boot ROM code, FPGA configuration and flash image match December 2024")


def verify_fpga(build):
    out = build / "out"
    elf_sections((out/"bootrom.elf").read_bytes())
    rtl = (out/"system-arty-a7-100t.v").read_text()
    check(all(s in rtl for s in ["reg_misr", "reg_mkey", "io_isr_enabled", "io_isr_key"]), "Missing Rocket ISR logic")
    dts = (out/"system-arty-a7-100t.dts").read_text()
    check(all(s in dts for s in ['secure-status = "okay"', 'microchip,mcp25625', 'clock-frequency = <50000000>']),
          "Device tree does not describe the protected CAN board")
    verify_flash(out/"carot.bit", out/"carot.mcs")
    timing = (out/"timing.rpt").read_text()
    check("All user specified timing constraints are met." in timing, "Routed design failed timing, see timing.rpt")
    drc = (out/"drc.rpt").read_text()
    check(bool(drc.strip()) and not re.search(r'\|\s*(?:Error|Critical Warning)\s*\|', drc),
          "Review Vivado errors in drc.rpt")
    impl = build / "work/vivado/arty-a7-100t-riscv/arty-a7-100t-riscv.runs/impl_1"
    route = (impl/"riscv_wrapper_route_status.rpt").read_text()
    check(re.search(r"# of nets with routing errors\.+\s*:\s*0\s*:", route), "Vivado routing errors")
    skew = (impl/"riscv_wrapper_bus_skew_routed.rpt").read_text()
    slacks = re.findall(r"^Slack \(([^)]+)\)\s*:\s*([-\d.]+)ns", skew, re.M)
    check(slacks and all(status == "MET" and float(ns) >= 0 for status, ns in slacks),
          "See the routed bus skew report")
    print("Boot ROM, Rocket RTL, board configuration, bitstream, MCS, timing and DRC passed")


def verify_rtl(build):
    with tempfile.TemporaryDirectory(prefix="rtl-test-", dir=build) as tmp:
        tmp = Path(tmp)
        expected = tmp / "rom.bin"
        expected.write_bytes(rom_bytes(build))
        name = "system-arty-a7-100t.v"
        for top, rtl, test, args in [
            ("IBuf", build / "out" / name, "ibuf.cpp", []),
            ("TLROM", build / "synthesis" / name, "bootrom.cpp", [expected]),
        ]:
            model = tmp / top
            subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "2", "-MAKEFLAGS", "OBJCACHE=",
                            "--top-module", top, "--Mdir", model, rtl, ROOT / "tests" / test], check=True)
            subprocess.run([model / ("V" + top), *args], cwd=model, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=ROOT/"build")
    parser.add_argument("--only", choices=["fpga", "image", "software", "enclave", "rtl", "archive"])
    args = parser.parse_args()
    revisions()
    parts = {"fpga": verify_fpga, "image": verify_image, "software": verify_software,
             "enclave": verify_enclave, "rtl": verify_rtl, "archive": verify_archive}
    for action in ([args.only] if args.only else ["software", "image", "fpga"]):
        parts[action](args.build.resolve())
