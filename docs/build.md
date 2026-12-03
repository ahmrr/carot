# Build environment

The verification host runs Ubuntu 22.04 x86-64, Vivado 2023.2 (build 4029153), OpenJDK 11, CMake 3.22.1, Python 3.10 and Makeself 2.4.5. The SoC pins sbt 1.3.13, Scala 2.13.10 and Chisel 3.6.0. Vivado's bundled CMake can precede the system CMake on PATH. The commands in the README select `/usr/bin/cmake` explicitly.

Install Vivado with Artix-7 support and source its `settings64.sh`. On the original host it is under `/tools/Xilinx/Vivado/2023.2/`. The pinned Digilent board files supply board part `digilentinc.com:arty-a7-100:part0:1.1` for device `xc7a100tcsg324-1`.

## Compilers

| Use | Reference compiler | CMake setting |
| --- | --- | --- |
| Boot ROM | Bare-metal RISC-V GCC 7.2.0, RV64IMAC/LP64 | The SoC unpacks the verified release archive |
| U-Boot, OpenSBI, Linux | Ubuntu `riscv64-linux-gnu-gcc` 11.4.0, binutils 2.38 | `CAROT_LINUX_CROSS` |
| Keystone SDK, Eyrie, eapp and host | GCC 13.2.0, RV64GC/LP64D, glibc 2.39 | `CAROT_SDK_CROSS` |
| Linux out-of-tree driver | GCC 13.2.0, RV64IMAFDC/LP64D, toolchain with glibc 2.37 | `CAROT_DRIVER_CROSS` |

The last two prefixes default to `/opt/riscv_keystone/bin/riscv64-unknown-linux-gnu-` and `/opt/riscv_2.37/bin/riscv64-unknown-linux-gnu-` when present. Otherwise the build searches PATH for `riscv64-unknown-linux-gnu-` tools. A prefix includes the trailing hyphen. Select toolchains at initial configuration, for example with `-DCAROT_SDK_CROSS=/opt/carot-sdk/bin/riscv64-unknown-linux-gnu-`. Use a fresh build directory when changing an installed compiler.

For hosts that need to build these compilers, two additional gitlinks preserve the historical GNU toolchain sources. The main CAROT build uses installed compilers.

```sh
git submodule update --init -- toolchains/riscv-gnu-toolchain toolchains/glibc-2.37
git -C toolchains/riscv-gnu-toolchain submodule update --init -- binutils gcc glibc gdb
```

The GNU toolchain commit is `710a81b00233d45828f87d51a7d174b320764dba`. It pins GCC `c891d8dc23e1a46ad9f3e757d09e57b500d40044`, binutils `c7f28aad0c99d1d2fec4e52ebfa3735d90ceb8e9`, and glibc `ef321e23c20eebc6d6fb4044425c00e6df27b05f`. The glibc 2.37 release pin is `a704fd9a133bfb10510e18702f48a6a9c88dbbd5`. The saved driver compiler configuration selected an external glibc 2.37 source directory with `--with-glibc-src`. See the upstream GNU toolchain README for its host prerequisites. Out-of-tree builds can use separate prefixes as follows, starting at the CAROT root.

```sh
repo=$(pwd -P)
mkdir -p build/toolchain-sdk build/toolchain-driver
(cd build/toolchain-sdk && "$repo/toolchains/riscv-gnu-toolchain/configure" \
    --prefix="$repo/build/sdk-tools" --with-arch=rv64gc --with-abi=lp64d && make -j2 linux)
(cd build/toolchain-driver && "$repo/toolchains/riscv-gnu-toolchain/configure" \
    --prefix="$repo/build/driver-tools" --with-arch=rv64imafdc --with-abi=lp64d \
    --with-glibc-src="$repo/toolchains/glibc-2.37" && make -j2 linux)
```

## Host programs and release assets

The build uses Git, GNU Make, Ninja, a JDK, CMake, Python, curl, device-tree-compiler, the native GCC toolchain, RISC-V cross binutils, flex, bison, bc, gawk, OpenSSL development headers, and Makeself. SD image creation uses `sfdisk`, `mkfs.fat`, mtools, fakeroot, GNU tar, and `mkfs.ext4`. Verification uses GNU `nm` and Sleuth Kit's `ifind` and `icat`. The image builder operates on regular files under the build directory.

The platform's three upstream release assets are checked by SHA-256. To build offline, put these exact files in `build/assets/` or pass `-DCAROT_ASSET_DIR=/absolute/cache` when configuring.

| Asset filename | Upstream GitHub release asset ID | SHA-256 |
| --- | --- | --- |
| `rom-toolchain.tar.gz` | 18060315 | `7ef88856836ab5b4b00c3dbc676c42783ffde1beac7675c0cfc54146befe4a9c` |
| `initrd` | 134982224 | `32e625f80ad8d3d3bb255ef6d8ab7011e2ae030c824e43b8e557eec6f04f5402` |
| `rootfs.tar.gz` | 134982229 | `44e3b1995b0c6b8a9a9d53451b4643ce1a1e310faab3452f97906a619c25e677` |

sbt and Coursier use `build/cache/sbt-boot/` and `build/cache/coursier/`. For offline use, prepopulate them with copies of a working sbt boot directory and Coursier v1 cache. A networked first build populates them through sbt. The archived Linux userspace identifies itself as Debian trixie/sid.

`CAROT_JOBS` controls jobs inside native compiler builds. The outer CMake `--parallel` controls concurrent components. For a 16 GiB workstation, use `--parallel 1` for the complete build. Vivado uses a single synthesis thread and launches one run at a time. The `design` target prepares the Vivado project. The `fpga` target uses that project and can retry failed runs while retaining completed IP runs. Reports and the detailed Vivado project remain under the build directory.

The `hdl` target emits the original FIRRTL-generated Verilog in `build/out/`. For synthesis the default represents its 64 KiB asynchronous boot ROM as a Verilog ROM array. Before handing that file to Vivado the build checks every data word against both the generated mux chain and the linked ROM plus its device tree. To synthesize the literal historical mux chain on a larger-memory machine, configure with `-DCAROT_ORIGINAL_ROM=ON`. Vivado exhausted the 16 GiB verification workstation on that chain, including with one synthesis thread.
