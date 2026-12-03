#!/usr/bin/env python3
"""Initialize the project dependencies and prepare a writable build tree."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOC = "upstream/vivado-risc-v"
KEYSTONE = "upstream/keystone"
TOP = [SOC, KEYSTONE, "upstream/vivado-boards", "upstream/vivado-library"]
CHILDREN = ["rocket-chip", "opensbi", "u-boot", "linux-stable",
            "ethernet/verilog-ethernet", "generators/gemmini", "generators/riscv-boom",
            "generators/sifive-cache", "generators/testchipip"]
ROCKET = ["cde", "hardfloat"]


def git(repo, *args, capture=False):
    return subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *map(str, args)],
                          check=True, stdout=subprocess.PIPE if capture else None,
                          text=True).stdout


def modules():
    for name in TOP:
        yield ROOT, name
    for name in CHILDREN:
        yield ROOT / SOC, name
    for name in ROCKET:
        yield ROOT / SOC / "rocket-chip", name


def init():
    for parent, paths in [(ROOT, TOP), (ROOT / SOC, CHILDREN), (ROOT / SOC / "rocket-chip", ROCKET)]:
        git(parent, "submodule", "update", "--init", "--checkout", "--", *paths)


def revisions():
    pins = {}
    for parent, name in modules():
        src = parent / name
        entry = git(parent, "ls-files", "--stage", "--", name, capture=True).split()
        if len(entry) != 4 or entry[0] != "160000" or not (src / ".git").exists():
            raise SystemExit(f"Missing pinned submodule {src}. Run python3 tools/sources.py init")
        if git(src, "rev-parse", "HEAD", capture=True).strip() != entry[1]:
            raise SystemExit(f"{src} must be at {entry[1]}. Run python3 tools/sources.py init")
        pins[src] = entry[1]
    return pins


def apply(repo, patch):
    git(repo, "apply", "--whitespace=nowarn", ROOT / "patches" / patch)


def stage(build):
    build = build.resolve()
    build.mkdir(exist_ok=True, parents=True)
    with (build / "sources.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pins = revisions()
        digest = hashlib.sha256()
        for src, sha in pins.items():
            digest.update((str(src.relative_to(ROOT)) + sha).encode())
        for f in [Path(__file__), ROOT/"config/isr-key", *sorted((ROOT/"patches").rglob("*.patch")),
                  *sorted((ROOT/"hardware/arty-a7-100t").glob("*"))]:
            digest.update(str(f.relative_to(ROOT)).encode())
            digest.update(f.read_bytes())
        work = build / "work"
        marker = work / ".carot-sources"
        version = digest.hexdigest() + "\n"
        if marker.is_file() and marker.read_text() == version:
            return
        if work.exists() and not marker.is_file():
            raise SystemExit(f"Refusing to replace an unrecognized directory: {work}")
        with tempfile.TemporaryDirectory(prefix=".assemble-", dir=build) as tmp:
            target = Path(tmp) / "work"
            target.mkdir()
            for src, sha in pins.items():
                if src in [ROOT / TOP[2], ROOT / TOP[3]]:
                    continue  # Vivado reads these catalogs directly.
                rel = src.relative_to(ROOT / "upstream")
                loc = target / rel
                git(target, "clone", "-q", "--shared", "--no-checkout", "--no-recurse-submodules", src, loc)
                git(loc, "checkout", "-q", "--detach", sha)
            soc = target / "vivado-risc-v"
            ks = target / "keystone"
            sb = soc / "opensbi"
            for patch in ["hardware/arty.patch", "firmware/bootrom.patch", "firmware/platform.patch", "linux/kernel-config.patch"]:
                apply(soc, patch)
            apply(soc / "rocket-chip", "hardware/rocket-isr.patch")
            for patch in ["firmware/monitor.patch", "enclave/sdk.patch", "enclave/eyrie.patch"]:
                apply(ks, patch)
            for name in ["ed25519", "sha3"]:
                shutil.copytree(ks / "bootrom" / name, soc / "bootrom" / name)
            for name in ["string.h", "test_dev_key.h", "use_test_keys.h"]:
                shutil.copyfile(ks / "bootrom" / name, soc / "bootrom" / name)
            shutil.copytree(ks / "sm/src", sb / "lib/utils/sm")
            headers = sb / "include/sbi_utils/sm"
            for f in (ks / "sm/src").rglob("*.h"):
                dst = headers / f.relative_to(ks / "sm/src")
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dst)
            apply(sb, "firmware/opensbi.patch")
            apply(sb, "firmware/exported-headers.patch")
            key = int((ROOT / "config/isr-key").read_text(), 0)
            if not 0 <= key <= 0xffffffff:
                raise ValueError("The Rocket ISR key is 32 bits")
            (soc / "patches/opensbi/carot_isr_key.h").write_text(f"#define CAROT_ISR_KEY 0x{key:08x}u\n")
            shutil.copytree(ROOT / "hardware/arty-a7-100t", soc / "board/arty-a7-100t/carot")
            (target / ".carot-sources").write_text(version)
            if work.exists():
                work.rename(Path(tmp) / "previous")
            try:
                target.rename(work)
            except BaseException:
                if (Path(tmp) / "previous").exists():
                    (Path(tmp) / "previous").rename(work)
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "pins", "stage"])
    parser.add_argument("--build", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    if args.action == "init":
        init()
    elif args.action == "pins":
        for repo, commit in revisions().items():
            print(commit, repo.relative_to(ROOT))
    else:
        stage(args.build)
