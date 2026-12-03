# CAROT

CAROT is a RISC-V ECU prototype for the Digilent Arty A7-100T. A single 50 MHz Rocket core implements instruction-set randomization (ISR) in user mode. The boot ROM measures the Keystone security monitor, OpenSBI starts it, and a Keystone enclave claims the FPGA's AXI SPI controller to communicate with an MCP25625 CAN controller.

This checkout reconstructs the December 2024 FPGA and February 2025 firmware and CAN enclave. It builds the bitstream, flash image, firmware, Debian SD image, Linux module, and randomized enclave package from pinned sources.

## Build

On the original Ubuntu 22.04 workstation, source the Vivado 2023.2 environment and use the system CMake. The release assets are downloaded and checked on first use. Compiler prefixes, offline caches, and host packages are described in the [build environment](docs/build.md).

```sh
python3 tools/sources.py init
/usr/bin/cmake -S . -B build -G Ninja
/usr/bin/cmake --build build --target carot --parallel 1
```

The full target verifies the products in `build/out/`. A build can be resumed with the same command. Each native project builds in a private copy under `build/work/`. The source submodules retain their pinned revisions.

| Target | Products in `build/out/` |
| --- | --- |
| `hdl` | Boot ROM ELF, Rocket Verilog, VHDL wrapper, and board device tree |
| `fpga` | `carot.bit`, `carot.mcs`, routed timing and design-rule reports |
| `firmware` | `boot.elf` containing OpenSBI, the Keystone monitor, and the U-Boot payload |
| `linux` | `Image` and its matching `keystone-driver.ko` |
| `enclave` | `can.ke` containing the host runner, randomized application, Eyrie runtime, and loader |
| `image` | `carot-sd.img` with firmware and Linux on FAT16, and the module and enclave under `/opt/carot` on ext4 |
| `verify` | Checks the generated artifacts and reads the packaged files back from the SD image |
| `rtl-test` | Simulates Rocket's instruction buffer and every boot ROM word with Verilator |
| `qemu-test` | Boots Linux from the generated SD root and loads the Keystone module on QEMU virt |
| `archive-check` | Compares rebuilt hardware and flash contents with the December prototype's recorded checksums |

For a software-only build, use `--target image`. For a quick build of the application and runtime, use `--target enclave`. To print the hardware and software dependency commits, run `python3 tools/sources.py pins`.

## On the board

Use the Arty A7-100T configuration image and boot the generated SD image. From a root shell on the board, load the matching module once, then start the enclave.

```sh
insmod /opt/carot/keystone-driver.ko
cd /tmp
/opt/carot/can.ke
```

The application claims `spi@60040000`, opens the Eyrie SPI/CAN driver, and waits for incoming CAN frames. The prototype uses the recovered development boot credentials and fixed 32-bit ISR key.

The [reconstruction notes](docs/reconstruction.md) map components to source trees and explain the differences from the saved prototype. The [verification record](docs/verification.md) distinguishes source equivalence, build checks, and board execution.

## Citation

If you use CAROT in your research, please cite the IEEE SecDev 2025 paper. [Published paper on IEEE Xplore](https://ieeexplore.ieee.org/document/11226476/) · [PDF on Ahmer Raza's website](https://ahmerr.com/papers/CAROT.pdf)

```bibtex
@inproceedings{raza2025carot,
  author    = {Raza, Ahmer and Zhang, Zhenkai},
  title     = {{CAROT}: A Secure {RISC-V} {ECU} with Trusted Execution and Moving Target Defense},
  booktitle = {2025 IEEE Secure Development Conference (SecDev)},
  year      = {2025},
  pages     = {176--185},
  publisher = {IEEE},
  doi       = {10.1109/SecDev66745.2025.00029}
}
```
