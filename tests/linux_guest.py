"""Boot CAROT Linux and its read-only SD image on QEMU virt with generic OpenSBI."""
import argparse
import os
from pathlib import Path
import select
import subprocess
import time


def boot(build):
    output = build / "out"
    log = build / "qemu-linux.log"
    command = [
        "qemu-system-riscv64", "-machine", "virt", "-m", "256M", "-smp", "1",
        "-display", "none", "-serial", "stdio", "-monitor", "none", "-nic", "none",
        "-no-reboot", "-bios", "default", "-kernel", output / "Image",
        "-drive", f"file={output / 'carot-sd.img'},format=raw,if=none,id=sd,readonly=on",
        "-device", "virtio-blk-device,drive=sd", "-append",
        "console=ttyS0 root=/dev/vda2 ro rootwait init=/bin/sh",
    ]
    marker = b"CAROT_GUEST_MODULE_REGISTERED"
    commands = (b"mount -t proc proc /proc\nuname -r\n"
                b"/sbin/insmod /opt/carot/keystone-driver.ko && "
                b"test -c /dev/keystone_enclave && echo " + marker + b"\n/sbin/poweroff -f\n")
    console = bytearray()
    sent = False
    deadline = time.monotonic() + 120
    with log.open("wb") as stream, subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    ) as guest:
        try:
            while time.monotonic() < deadline:
                if not select.select([guest.stdout], [], [], 1)[0]:
                    continue
                block = os.read(guest.stdout.fileno(), 65536)
                if not block:
                    break
                stream.write(block)
                stream.flush()
                console.extend(block)
                if not sent and b"Run /bin/sh as init process" in console and b"# " in console[-100:]:
                    guest.stdin.write(commands)
                    guest.stdin.flush()
                    sent = True
        finally:
            if guest.poll() is None:
                guest.terminate()
    if marker not in console.replace(b"\r", b"").splitlines():
        raise SystemExit(f"Guest failed to register /dev/keystone_enclave. See {log}")
    print(f"CAROT Linux booted, mounted the SD root and loaded its Keystone driver. Console: {log}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    boot(parser.parse_args().build.resolve())
