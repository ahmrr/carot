# Reconstruction notes

The starting point is the ISR Arty project flashed on December 23, 2024, the firmware on the February 23, 2025 ISR SD image, and the February 25 CAN enclave package. The saved editor workspace links the ISR Rocket checkout, its nested OpenSBI tree, and the separate Keystone MMIO checkout. The February SD image contains the matching firmware and Linux kernel. Its root partition predates installation of the module and enclave package.

On the original workstation the board, ROM and effective firmware came from `~/current/keystone-risc-v-isr/`. The matching SDK, Eyrie SPI/CAN sources, and example came from `~/current/keystone-isr/`. The earlier `~/current/infrastructure/patches/isr.patch` records the CSR and instruction-definition edits. The two additional edits in the working Rocket core connect those CSRs to instruction fetch. Recovering all four files reproduces the saved Verilog. These locations are provenance references. The build reads its inputs from this repository, installed tools, and checksum-verified release assets.

## Source map

| Module | Upstream commit | CAROT source |
| --- | --- | --- |
| Vivado RISC-V SoC | `f04eda420fb7ec10692aab7398c755da44b79db8` | Arty DTS and constraints in `patches/hardware`, boot ROM and platform glue in `patches/firmware` |
| Rocket Chip | `33c16e3e9c04cdd1a7da89427696f6619bc2daa0` | `rocket-isr.patch` adds the two CSRs and connects user-mode instruction decoding in IBuf and RocketCore |
| OpenSBI v1.4 | `a2b255b88918715173942f2c5e1f97ac9e90c877` | TLB handling, configuration, monitor integration, and board initialization |
| Keystone MMIO branch | `5cab7646fcaa59adef1a450d22a2e5ecb3ef7720` | SDK, security monitor, Linux driver, and Eyrie runtime form one source tree at this revision |
| U-Boot v2022.01 | `d637294e264adfeb29f390dfc393106fd4d41b17` | Built as the OpenSBI payload using the upstream SoC's board port |
| Linux v6.7.4 | `18d179e11910a53ef98791eabc410d5abcfa377e` | Upstream SoC driver patches plus the recovered kernel configuration |
| Digilent board definitions | `8ed4f9981da1d80badb0b1f65e250b2dbf7a564d` | Arty A7-100 board file 1.1 |
| Digilent Vivado library | `f4613fff005b098065fd5d619a2b88e55720a423` | IP catalog configured in the archived project |

The SoC gitlink also pins the Scala generator dependencies and Ethernet RTL. `tools/sources.py init` selects the nested components used by this design, including Rocket's CDE and HardFloat. The original upstream licenses are available in their respective submodules.

## Hardware and boot

The saved project contains an AXI Quad SPI instance, five CAN interface pins, and a 64 KiB MMIO window at `0x60040000`. The upstream Arty generation script predates the CAN changes. This reconstruction uses the saved block design, its IP customization files, both MIG project inputs, the Arty constraints, and newly generated Rocket RTL. Vivado recreates its own wrappers, IP products and checkpoints.

FIRRTL expresses the boot ROM lookup as 8,191 chained comparisons. The default Vivado input represents the same asynchronous lookup as an initialized distributed ROM, with the original address wires and TileLink signals. The build preserves the generated Verilog alongside this synthesis input. See the [build environment](build.md) for the switch to synthesize the historical form.

The ROM pulls SHA3 and Ed25519 sources and prototype key headers from the pinned Keystone boot ROM. After loading `boot.elf` it measures the monitor and puts the endorsement data in the expected DRAM region. The firmware's board initializer passes the device tree to the monitor. The SPI node has `status = "disabled"` and `secure-status = "okay"`. Eyrie claims the device, maps its registers, and uses its polled SPI/MCP25625 driver.

The effective monitor lived inside the hardware checkout under `opensbi/lib/utils/sm`. It contains ISR and device changes absent from the standalone Keystone SM copy. The build first patches Keystone's monitor, copies it into OpenSBI, then reconstructs the separate exported header tree. Two exported headers differed from their internal counterparts in the archived build. The platform uses OpenSBI v1.4 as recorded in Git and the version header.

## ISR and the CAN application

Rocket exposes machine CSRs `misr` and `mkey`. Its instruction buffer applies the 32-bit key, or the low 16 bits for RVC, only when ISR is enabled and the hart is in U-mode. The board's firmware initializer sets the prototype key. The embedded monitor enables ISR when entering an enclave and disables it when returning to the host. The SDK and runtime also expose the recovered explicit ISR calls.

The build reads `config/isr-key` once for the firmware definition and uses the same value to encode the linked eapp's `.text` section. The runtime, runner, and loader retain their original instruction encoding. The archived key is a development constant. RSA-wrapped key loading and a separate fail-safe controller described in the paper have no identified implementation in these source trees.

The CAN eapp retains the eight-word input, lane-fit calculation, and steering reply. Its receiver consumes each frame individually and carries the next frame into the next update. The Eyrie driver bounds transfers by frame capacity and keeps a pending second receive frame across calls. These changes preserve the normal protocol while removing the unsafe buffer handling from the demonstration. The new image installs the module and runnable package together under `/opt/carot`. The external CARLA CAN harness is outside this board build.

## Research references

Ahmer Raza and Zhenkai Zhang describe the architecture in *CAROT: A Secure RISC-V ECU with Trusted Execution and Moving Target Defense*. Ahmer Raza's Clemson University honors thesis, *carroot: A Secure Automotive ECU for Connected Vehicles*, is dated May 3, 2024 and documents an earlier version of the prototype.
