# Verification

## Comparison with the saved prototype

The regenerated `rocket64b1` outputs below match the December 2024 Arty files byte for byte. The ROM comparison uses its executable section because the ELF contains build paths in debug information.

| Rebuilt data | Bytes | SHA-256 of the matching data |
| --- | ---: | --- |
| `system-arty-a7-100t.v` | 9,383,454 | `be282ac801725ea700eca88b70ced2ca6a39927f02b076128b1d97b90605ab3e` |
| `rocket.vhdl` | 49,311 | `f7f435fdeecfe4679918b8dbf1ee2f40d3f148c42ebd2e1ecb59441675084c18` |
| `system-arty-a7-100t.dts` | 5,292 | `117786e58bef25babdce13519e2ae08dacae8ef2946795503bab68ab329b5d9b` |
| `bootrom.elf` section `.text` | 61,384 | `0e5576f3f956a3c82b6a527e7776e7649eddb76dea461a44860f6ff2b1ceaa9a` |
| FPGA configuration payload inside `carot.bit` | 2,892,624 | `31edd5a3652bbe67330911ebbffa4b721aa30892405e8c24b03bfc871c8353c5` |
| Entire SPI flash image `carot.mcs` | 7,955,448 | `b8e1395126bbc781f2d648d80fdf85f252f4c1f04653b9e04ed4ca7ab90edd56` |

Vivado synthesized the compact boot ROM form into the same Rocket logic as the archived design. A line-by-line comparison of the two 890,702-line post-synthesis functional Verilog netlists found two differing header comments, recording the date and output path. The complete netlist from the first Verilog timescale directive onward has SHA-256 `0ab25656e78ffde099e3643ef175ee1671242954b932dda6ef59dcf7fec0bd8c` in both builds. Each Rocket IP synthesis report lists 44,068 slice LUTs and 24 block RAM tiles.

The routed Arty design met all specified timing constraints, with worst setup slack of +0.253 ns, worst hold slack of +0.027 ns, and zero failing endpoints. Vivado routed all 77,063 routable nets. The 26 reported bus-skew paths met their constraints. DRC reported 32 warnings across the same five rules and in the same counts as the archive, with zero errors or critical warnings. The `.bit` header carries the build date and time.

The archived February application provides a second independent check. Running the recovered encoder on its plain `can_noisr` ELF with the prototype key and the Keystone toolchain's `objcopy` reproduced the complete archived encoded `can` ELF. The packaged application in this repository is built from the bounded CAN source described in the [reconstruction notes](reconstruction.md).

All 67 monitor source and build files under OpenSBI's `lib/utils/sm` match the late hardware checkout. Its 33 exported monitor headers also match. The packaged host runner was started under RV64 QEMU using the ELF loader and four shared libraries extracted from the new Debian SD image. The loader resolved every dependency and the runner returned its expected result for a missing argument list.

## Fresh-clone build

A separate clone initialized all 15 required gitlinks from local mirrors of the pinned repositories. From an empty build directory it built OpenSBI and U-Boot, the Linux kernel and module, the SDK, Eyrie, the CAN package, and the SD image. It used the installed compilers and the checksummed initrd and Debian root filesystem. The package and image checks passed, QEMU booted the resulting system, and the clone's Git working tree stayed clean. The archived project worktrees and their generated binaries were outside this build.

## Checks available in a new checkout

- `/usr/bin/cmake --build build --target verify` builds the complete board and SD image. It checks the firmware's Keystone entry points, the 64-bit RISC-V binaries, the Linux module's version string against the kernel, and the enclave package's contents and launch arguments. It independently decodes the package's 16- and 32-bit instructions and compares them with the linked eapp. A host test feeds two eight-word updates, crosses a frame-read boundary, and checks both steering replies.
- `/usr/bin/cmake --build build --target archive-check` checks the six December hardware digests in the table above. This target makes the historical comparison available on a machine without the original prototype folders.
- The SD verification reads the MBR and ext4 UUID and extracts files from both partitions. It compares the embedded firmware, kernel, module, and enclave package with the build outputs. It checks the initrd against its release checksum and the boot menu against the root filesystem UUID.
- FPGA verification checks the Arty part in the bitstream, the flash image's Intel HEX addresses and checksums, routed timing, and design-rule violations. It compares the flash bytes at address zero with the complete bitstream configuration payload. The full reports are `build/out/timing.rpt` and `build/out/drc.rpt`.
- `/usr/bin/cmake --build build --target rtl-test` runs the optional Verilator tests. On the generated IBuf it checks ordinary RV64 and compressed instructions with ISR enabled and disabled, including expansion and preservation of the adjacent halfword. On the boot ROM supplied to Vivado it compares all 8,192 words with the linked ROM, appended device tree, and zero padding. It also exercises the address mirroring and TileLink response signals.
- `/usr/bin/cmake --build build --target qemu-test` boots the rebuilt Linux kernel with the SD image attached read-only. Under QEMU 6.2.0 on the generic RV64 virt machine, Debian mounted, `insmod` loaded the rebuilt module, and `/dev/keystone_enclave` appeared. QEMU supplies its generic OpenSBI for this check. The console transcript is `build/qemu-linux.log`.

After a partial build, `python3 tools/verify.py --build build --only software` checks the firmware, Linux and enclave artifacts. Use `--only image`, `--only enclave`, or `--only fpga` to check just that product.

## Board execution

Verification on the build host covers artifact contents and simulated instruction fetch. Booting the SD image on an Arty A7-100T, loading the driver, claiming the MMIO device and exchanging frames with a physical MCP25625 remain hardware checks.
