#!/usr/bin/env python3
"""Build CAROT's modules in the private tree created by sources.py."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from sources import ROOT

BOARD = "arty-a7-100t"
CONFIG = "rocket64b1"
ASSETS = {
    "rom-toolchain.tar.gz": (18060315, "7ef88856836ab5b4b00c3dbc676c42783ffde1beac7675c0cfc54146befe4a9c"),
    "initrd": (134982224, "32e625f80ad8d3d3bb255ef6d8ab7011e2ae030c824e43b8e557eec6f04f5402"),
    "rootfs.tar.gz": (134982229, "44e3b1995b0c6b8a9a9d53451b4643ce1a1e310faab3452f97906a619c25e677"),
}


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(args, cwd, env=None):
    subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True)


def asset(name, directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    asset_id, digest = ASSETS[name]
    if path.is_file():
        if checksum(path) != digest:
            raise SystemExit(f"Checksum mismatch for {path}, expected {digest}")
        return path
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        candidate = Path(tmp) / name
        url = f"https://api.github.com/repos/eugene-tarassov/vivado-risc-v/releases/assets/{asset_id}"
        run(["curl", "--fail", "--location", "--retry", "3", "--header",
             "Accept: application/octet-stream", "--output", candidate, url], directory)
        if checksum(candidate) != digest:
            raise SystemExit(f"Downloaded asset {name} does not match SHA-256 {digest}")
        candidate.replace(path)
    return path


class Build:
    def __init__(self, directory, jobs):
        self.build = directory.resolve()
        self.work = self.build / "work"
        self.soc = self.work / "vivado-risc-v"
        self.ks = self.work / "keystone"
        self.kernel = self.soc / "linux-stable"
        self.out = self.build / "out"
        self.out.mkdir(parents=True, exist_ok=True)
        self.cache = self.build / "cache"
        self.cache.mkdir(exist_ok=True)
        self.assets = Path(os.getenv("CAROT_ASSET_DIR") or self.build / "assets").resolve()
        self.jobs = jobs
        self.linux_cc = os.getenv("CAROT_LINUX_CROSS") or "riscv64-linux-gnu-"
        self.sdk_cc = os.getenv("CAROT_SDK_CROSS") or self.default_cross("/opt/riscv_keystone")
        self.driver_cc = os.getenv("CAROT_DRIVER_CROSS") or self.default_cross("/opt/riscv_2.37")
        self.cmake = os.getenv("CAROT_CMAKE") or "/usr/bin/cmake"

    @staticmethod
    def default_cross(prefix):
        name = "riscv64-unknown-linux-gnu-"
        tool = Path(prefix) / "bin" / name
        return str(tool) if Path(str(tool) + "gcc").is_file() else name

    def soc_make(self, *args, env=None):
        run(["make", f"BOARD={BOARD}", f"CONFIG={CONFIG}", f"CROSS_COMPILE_LINUX={self.linux_cc}",
             *args], self.soc, env)

    def firmware(self):
        self.soc_make(f"-j{self.jobs}", f"KEYSTONE_SDK={self.ks / 'sdk'}", "bootloader")
        shutil.copy2(self.soc / "workspace/boot.elf", self.out / "boot.elf")

    def linux(self):
        self.soc_make("workspace/patch-linux-done")
        args = ["make", f"-j{self.jobs}", "ARCH=riscv", f"CROSS_COMPILE={self.linux_cc}"]
        run([*args, "olddefconfig"], self.kernel)
        run([*args, "Image", "modules"], self.kernel)
        drv = self.ks / "linux-keystone-driver"
        run(["make", f"-j{self.jobs}", "ARCH=riscv", f"CROSS_COMPILE={self.driver_cc}",
             f"KEYSTONE_SDK_DIR={self.ks / 'sdk'}", f"M={drv}", "modules"], self.kernel)
        shutil.copy2(self.kernel / "arch/riscv/boot/Image", self.out / "Image")
        shutil.copy2(drv / "keystone-driver.ko", self.out / "keystone-driver.ko")

    def hdl(self):
        archive = asset("rom-toolchain.tar.gz", self.assets)
        gcc = self.soc / "workspace/gcc"
        gcc.mkdir(parents=True, exist_ok=True)
        # The original Makefile uses both the archive and its unpacked directory as targets.
        link = gcc / "tools.tar.gz"
        if not link.exists():
            link.symlink_to(archive)
        env = dict(os.environ, COURSIER_CACHE=str(self.cache / "coursier"))
        jvm = " ".join([f"-Dsbt.boot.directory={self.cache / 'sbt-boot'}",
                        f"-Dsbt.global.base={self.cache / 'sbt-global'}",
                        f"-Dsbt.ivy.home={self.cache / 'ivy'}", f"-Dcoursier.cache={self.cache / 'coursier'}",
                        f"-Duser.home={self.cache / 'java-home'}", "-XX:ActiveProcessorCount=2", "-Xmx5G"])
        self.soc_make(f"JAVA_OPTIONS={jvm}", f"workspace/{CONFIG}/rocket.vhdl", env=env)
        generated = self.soc / "workspace" / CONFIG
        for name in ["rocket.vhdl", f"system-{BOARD}.v", f"system-{BOARD}.dts"]:
            shutil.copy2(generated / name, self.out / name)
        shutil.copy2(self.soc / "bootrom/bootrom.elf", self.out / "bootrom.elf")

    def vivado(self, script):
        env = dict(os.environ, CAROT_SOC=str(self.soc), CAROT_ROOT=str(ROOT),
                   CAROT_OUT=str(self.out), XILINX_LOCAL_USER_DATA="no")
        target = self.work / "vivado"
        target.mkdir(exist_ok=True)
        run(["vivado", "-mode", "batch", "-nojournal", "-log", script + ".log",
             "-source", ROOT / "hardware" / (script + ".tcl")], target, env)

    def design(self):
        self.vivado("design")

    def fpga(self):
        self.vivado("build")

    def enclave(self):
        from enclave import build_enclave
        build_enclave(self)

    def image(self):
        from sdimage import build_image
        build_image(self, asset("initrd", self.assets), asset("rootfs.tar.gz", self.assets))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["firmware", "linux", "hdl", "design", "fpga", "enclave", "image"])
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=2)
    opts = parser.parse_args()
    if opts.jobs < 1:
        parser.error("--jobs must be positive")
    project = Build(opts.build, opts.jobs)
    with (project.build / "sources.lock").open("a") as source_lock, \
            (project.build / (opts.phase + ".lock")).open("a") as phase_lock:
        fcntl.flock(source_lock, fcntl.LOCK_SH)
        fcntl.flock(phase_lock, fcntl.LOCK_EX)
        getattr(project, opts.phase)()
