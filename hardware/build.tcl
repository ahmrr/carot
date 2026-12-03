# Recreate the archived Arty project from its source block design and generated Rocket RTL.
proc build_carot {} {
    if {[version -short] ne "2023.2"} {error "This block design requires Vivado 2023.2"}
    set root $::env(CAROT_ROOT)
    set soc $::env(CAROT_SOC)
    set out $::env(CAROT_OUT)
    set vivado_board_name arty-a7-100t
    set name arty-a7-100t-riscv
    set proj [file normalize [file join [pwd] $name]]
    set board [file join $soc board arty-a7-100t]
    set_param board.repoPaths [list [file join $root upstream vivado-boards new board_files]]
    create_project -force $name $proj -part xc7a100tcsg324-1
    set_property board_part digilentinc.com:arty-a7-100:part0:1.1 [current_project]
    set_property ip_repo_paths [list [file join $root upstream vivado-library]] [current_project]
    update_ip_catalog
    set source_fileset [get_filesets sources_1]
    set constraint_fileset [get_filesets constrs_1]
    set previous [pwd]
    cd [file join $soc workspace rocket64b1]
    add_files -norecurse -fileset $source_fileset [list \
        rocket.vhdl system-arty-a7-100t.v ../../uart/uart.v ../../sdc/sd_defines.h \
        ../../sdc/axi_sdc_controller.v ../../sdc/sd_cmd_master.v ../../sdc/sd_cmd_serial_host.v \
        ../../sdc/sd_data_master.v ../../sdc/sd_data_serial_host.v \
        ../../vhdl-wrapper/src/net/largest/riscv/vhdl/bscan2jtag.vhdl \
        [file join $board ethernet-arty-a7-100t.v] ../../board/mem-reset-control.v ../../board/fan-control.v]
    add_files -norecurse -fileset $constraint_fileset [list \
        [file join $board top.xdc] [file join $board sdc.xdc] [file join $board uart.xdc]]
    source [file join $board ethernet-arty-a7-100t.tcl]
    add_files -norecurse -fileset $constraint_fileset [list ../../board/timing-constraints.tcl [file join $board can.xdc]]
    set_property used_in implementation [get_files -of_objects $constraint_fileset]
    cd $previous

    set dest [file join $proj ${name}.srcs sources_1 bd riscv]
    set mig [file join $dest ip riscv_mig_7series_0_0]
    file mkdir $dest
    file copy -force [file join $root hardware ip] $dest
    file mkdir $mig
    file copy -force [file join $board carot riscv.bd] $dest
    foreach file {board.prj mig_a.prj} {file copy -force [file join $board carot $file] $mig}
    add_files -norecurse [file join $dest riscv.bd]
    set design [get_files riscv.bd]
    cd $mig
    open_bd_design $design
    cd $previous
    if {[llength [get_bd_cells -quiet IO/axi_quad_spi_0]] != 1} {error "SPI controller missing"}
    foreach pin {can_cs can_mosi can_miso can_sck can_int} {
        if {[llength [get_bd_ports -quiet $pin]] != 1} {error "Missing CAN board port $pin"}
    }
    validate_bd_design
    save_bd_design
    generate_target all $design
    add_files -norecurse [make_wrapper -files $design -top]
    set_property top riscv_wrapper $source_fileset
    update_compile_order -fileset $source_fileset
    set_param general.maxThreads 2
    launch_runs impl_1 -to_step write_bitstream -jobs 1
    wait_on_run impl_1
    set impl [get_runs impl_1]
    if {[get_property PROGRESS $impl] ne "100%" || ![string match "*Complete*" [get_property STATUS $impl]]} {
        error "Implementation failed: [get_property STATUS $impl]"
    }
    open_run impl_1
    report_timing_summary -file [file join $out timing.rpt]
    report_drc -file [file join $out drc.rpt]
    set bit [file join [get_property DIRECTORY $impl] riscv_wrapper.bit]
    file copy -force $bit [file join $out carot.bit]
    write_cfgmem -force -format mcs -interface SPIx4 -size 16 -loadbit [list up 0x0 $bit] -file [file join $out carot.mcs]
    close_project
}
if {[catch {build_carot} message options]} {
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
