"""Construct a regular-file SD image and install the CAROT driver and enclave."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

MIB = 1024 * 1024
DISK_MIB = 1500
FAT_MIB = 64
EXT_START = 1 + FAT_MIB
ROOT_UUID = "68d82fa1-1bb5-435f-a5e3-862176586eec"
KERNEL = "v6.7.4"


def call(*args, **kwargs):
    subprocess.run(list(map(str, args)), check=True, **kwargs)


def allocate(path, mib):
    with path.open("wb") as stream:
        stream.truncate(mib * MIB)


def root_partition(tmp, archive, output):
    # One fakeroot process preserves archive ownership, special files and modes until mkfs.
    root = tmp / "root"
    root.mkdir()
    call("tar", "--numeric-owner", "--same-permissions", "--same-owner", "-xpf", archive, "-C", root)
    target = root / "opt/carot"
    target.mkdir(parents=True, exist_ok=True)
    for name, mode in [("keystone-driver.ko", 0o644), ("can.ke", 0o755)]:
        dest = target / name
        shutil.copyfile(output / name, dest)
        dest.chmod(mode)
        os.chown(dest, 0, 0)
    root.chmod(0o755)
    os.chown(root, 0, 0)
    call("mkfs.ext4", "-q", "-F", "-E", "nodiscard", "-U", ROOT_UUID, "-L", "rootfs",
         "-d", root, tmp / "root.ext4")


def build_image(project, initrd, rootfs):
    with tempfile.TemporaryDirectory(prefix="sd-", dir=project.out) as directory:
        tmp = Path(directory)
        fat, ext, disk = tmp/"boot.fat", tmp/"root.ext4", tmp/"carot-sd.img"
        allocate(fat, FAT_MIB)
        allocate(ext, DISK_MIB - EXT_START)
        allocate(disk, DISK_MIB)
        call("mkfs.fat", "-F", "16", "-n", "BOOT", fat)
        call("mmd", "-i", fat, "::/extlinux")
        config = tmp / "extlinux.conf"
        config.write_text(f"default CAROT\ntimeout 50\nlabel CAROT\n"
                          f"  kernel /extlinux/image-{KERNEL}\n  initrd /extlinux/initrd-{KERNEL}.img\n"
                          f"  append ro root=UUID={ROOT_UUID} earlycon initramfs.runsize=24M locale.LANG=en_US.UTF-8\n")
        for src, name in [(config, "extlinux/extlinux.conf"), (initrd, f"extlinux/initrd-{KERNEL}.img"),
                          (project.out/"Image", f"extlinux/image-{KERNEL}"), (project.out/"boot.elf", "boot.elf")]:
            call("mcopy", "-i", fat, src, "::/" + name)
        call("fakeroot", "--", sys.executable, "-B", __file__, tmp, rootfs, project.out)
        layout = f"label: dos\nstart=2048, size={FAT_MIB * 2048}, type=e, bootable\nstart={EXT_START * 2048}, type=83\n"
        call("sfdisk", disk, input=layout, text=True)
        with disk.open("r+b") as dest:
            for part, start in [(fat, 1), (ext, EXT_START)]:
                dest.seek(start * MIB)
                with part.open("rb") as src:
                    while block := src.read(MIB):
                        if block.count(0) == len(block):
                            dest.seek(len(block), 1)
                        else:
                            dest.write(block)
        disk.replace(project.out / "carot-sd.img")


if __name__ == "__main__":
    root_partition(*(Path(x) for x in sys.argv[1:]))
