cmake_minimum_required(VERSION 3.16)
project(CAROT LANGUAGES NONE)
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_BINARY_DIR)
  message(FATAL_ERROR "Configure with a separate build directory, for example -B build")
endif()
find_package(Python3 3.8 REQUIRED COMPONENTS Interpreter)
set(CAROT_JOBS 2 CACHE STRING "Parallel compiler jobs in each native build")
set(CAROT_ASSET_DIR "${CMAKE_BINARY_DIR}/assets" CACHE PATH "Checksummed release asset cache")
set(CAROT_LINUX_CROSS "" CACHE STRING "OpenSBI, U-Boot and Linux compiler prefix")
set(CAROT_SDK_CROSS "" CACHE STRING "Keystone compiler prefix")
set(CAROT_DRIVER_CROSS "" CACHE STRING "Linux module compiler prefix")
set(out "${CMAKE_BINARY_DIR}/out")
set(source_state "${CMAKE_BINARY_DIR}/carot-source-state")
set(tools "${CMAKE_SOURCE_DIR}/tools")
set(python "${Python3_EXECUTABLE}" -B)
set(env "${CMAKE_COMMAND}" -E env "CAROT_CMAKE=${CMAKE_COMMAND}" "CAROT_ASSET_DIR=${CAROT_ASSET_DIR}"
        "CAROT_LINUX_CROSS=${CAROT_LINUX_CROSS}" "CAROT_SDK_CROSS=${CAROT_SDK_CROSS}"
        "CAROT_DRIVER_CROSS=${CAROT_DRIVER_CROSS}")

# Keep Ninja's declared output outside the private tree that the preparer creates and replaces.
add_custom_target(prepare
  COMMAND ${python} "${tools}/sources.py" stage --build "${CMAKE_BINARY_DIR}"
  COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${CMAKE_BINARY_DIR}/work/.carot-sources" "${source_state}"
  BYPRODUCTS "${source_state}"
  VERBATIM)
function(carot_phase name)
  cmake_parse_arguments(ARG "" "" "OUTPUTS;PRIVATE_OUTPUTS;DEPENDS;FILES" ${ARGN})
  set(stamp "${CMAKE_BINARY_DIR}/stamps/${name}")
  set(outputs ${ARG_PRIVATE_OUTPUTS})
  foreach(file IN LISTS ARG_OUTPUTS)
    list(APPEND outputs "${out}/${file}")
  endforeach()
  set(deps "")
  foreach(phase IN LISTS ARG_DEPENDS)
    list(APPEND deps "${CMAKE_BINARY_DIR}/stamps/${phase}")
  endforeach()
  add_custom_command(OUTPUT "${stamp}" ${outputs}
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${CMAKE_BINARY_DIR}/stamps"
    COMMAND ${env} ${python} "${tools}/build.py" ${name} --build "${CMAKE_BINARY_DIR}" --jobs "${CAROT_JOBS}"
    COMMAND "${CMAKE_COMMAND}" -E touch "${stamp}"
    DEPENDS "${source_state}" "${tools}/build.py" "${CMAKE_BINARY_DIR}/carot-settings" ${deps} ${ARG_FILES}
    VERBATIM)
  add_custom_target(${name} DEPENDS "${stamp}" ${outputs})
  add_dependencies(${name} prepare ${ARG_DEPENDS})
endfunction()
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/carot-settings"
  CONTENT "${CAROT_LINUX_CROSS}\n${CAROT_SDK_CROSS}\n${CAROT_DRIVER_CROSS}\n${CAROT_ASSET_DIR}\n${CMAKE_COMMAND}\n")
carot_phase(firmware OUTPUTS boot.elf)
carot_phase(linux OUTPUTS Image keystone-driver.ko)
carot_phase(hdl OUTPUTS bootrom.elf rocket.vhdl system-arty-a7-100t.v system-arty-a7-100t.dts)
option(CAROT_ORIGINAL_ROM "Synthesize the original FIRRTL boot ROM mux chain on a large-memory host" OFF)
set(synthesis_rtl "${CMAKE_BINARY_DIR}/synthesis/system-arty-a7-100t.v")
set(rom_options "")
if(CAROT_ORIGINAL_ROM)
  set(rom_options --original)
endif()
file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/rom-mode" CONTENT "${CAROT_ORIGINAL_ROM}\n")
add_custom_command(OUTPUT "${synthesis_rtl}"
  COMMAND ${python} "${tools}/rom.py" --build "${CMAKE_BINARY_DIR}" ${rom_options}
  DEPENDS "${out}/system-arty-a7-100t.v" "${out}/bootrom.elf" "${tools}/rom.py" "${CMAKE_BINARY_DIR}/rom-mode"
  VERBATIM)
add_custom_target(synthesis-rtl DEPENDS "${synthesis_rtl}")
add_dependencies(synthesis-rtl hdl)
file(GLOB_RECURSE ip_sources CONFIGURE_DEPENDS "${CMAKE_SOURCE_DIR}/hardware/ip/*.xci")
carot_phase(design DEPENDS hdl FILES "${CMAKE_SOURCE_DIR}/hardware/design.tcl" "${synthesis_rtl}" ${ip_sources}
  PRIVATE_OUTPUTS "${CMAKE_BINARY_DIR}/work/vivado/arty-a7-100t-riscv/arty-a7-100t-riscv.xpr")
carot_phase(fpga DEPENDS design OUTPUTS carot.bit carot.mcs timing.rpt drc.rpt FILES "${CMAKE_SOURCE_DIR}/hardware/build.tcl")
carot_phase(enclave OUTPUTS can.ke FILES "${tools}/isr.py" "${tools}/enclave.py"
  "${CMAKE_SOURCE_DIR}/apps/can/can.c" "${CMAKE_SOURCE_DIR}/apps/can/host.cpp" "${CMAKE_SOURCE_DIR}/apps/can/CMakeLists.txt")
carot_phase(image DEPENDS linux firmware enclave OUTPUTS carot-sd.img FILES "${tools}/sdimage.py")
add_custom_target(verify COMMAND ${python} "${tools}/verify.py" --build "${CMAKE_BINARY_DIR}" VERBATIM)
add_dependencies(verify fpga image)
add_custom_target(rtl-test COMMAND ${python} "${tools}/verify.py" --build "${CMAKE_BINARY_DIR}" --only rtl VERBATIM)
add_dependencies(rtl-test synthesis-rtl)
add_custom_target(qemu-test COMMAND ${python} "${CMAKE_SOURCE_DIR}/tests/linux_guest.py" --build "${CMAKE_BINARY_DIR}" VERBATIM)
add_dependencies(qemu-test image)
add_custom_target(archive-check COMMAND ${python} "${tools}/verify.py" --build "${CMAKE_BINARY_DIR}" --only archive VERBATIM)
add_dependencies(archive-check fpga)
add_custom_target(carot ALL)
add_dependencies(carot verify)
