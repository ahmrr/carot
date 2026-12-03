"""Use Keystone's native SDK and Eyrie builds, then package the encoded application."""
import os
from pathlib import Path
import shutil
import tempfile

from build import run
from sources import ROOT
from isr import encode_elf


def build_enclave(project):
    ks, work = project.ks, project.work
    sdk = work / "sdk-install"
    env = dict(os.environ, CAROT_SDK_CROSS=project.sdk_cc)
    def tool(name):
        path = shutil.which(project.sdk_cc + name)
        if not path:
            raise SystemExit(f"Missing Keystone tool {project.sdk_cc}{name}")
        return path
    def configure(source, binary, *extra):
        run([project.cmake, "-S", source, "-B", binary, f"-DKEYSTONE_SDK_DIR={sdk}",
             f"-DCMAKE_C_COMPILER={tool('gcc')}", f"-DCMAKE_CXX_COMPILER={tool('g++')}",
             f"-DCMAKE_ASM_COMPILER={tool('gcc')}", f"-DCMAKE_OBJCOPY={tool('objcopy')}", *extra], work, env)
    def compile_at(directory, jobs):
        run([project.cmake, "--build", directory, "--parallel", str(jobs)], work, env)

    sdk_build = work / "sdk-build"
    configure(ks / "sdk", sdk_build, "-DKEYSTONE_BITS=64", "-DCMAKE_CXX_FLAGS=-include cstdint")
    compile_at(sdk_build, project.jobs)
    run([project.cmake, "--install", sdk_build], work, env)
    runtime = ks / "runtime"
    rt_build = work / "eyrie-build"
    configure(runtime, rt_build, "-DDRIVERS=ON", "-DIO_SYSCALL=ON", "-DLINUX_SYSCALL=ON", "-DENV_SETUP=ON")
    # Upstream appends selected options to this file. Start each packaging pass clean.
    (rt_build / ".options_log").write_text("")
    compile_at(rt_build, 1)
    app = work / "can-build"
    configure(ROOT / "apps/can", app)
    compile_at(app, project.jobs)
    pkg = work / "can-package"
    pkg.mkdir(exist_ok=True)
    for name in ["loader.bin", ".options_log", "eyrie-rt"]:
        shutil.copy2(runtime / name, pkg / name)
    shutil.copy2(app / "can-runner", pkg / "can-runner")
    encode_elf(app / "can", pkg / "can", int((ROOT / "config/isr-key").read_text(), 0), tool("objcopy"))
    with tempfile.TemporaryDirectory(dir=project.out) as tmp:
        result = Path(tmp) / "can.ke"
        run(["makeself", "--noprogress", pkg, result, "Keystone Enclave Package",
             "./can-runner", "can", "eyrie-rt", "loader.bin"], work)
        result.replace(project.out / "can.ke")
