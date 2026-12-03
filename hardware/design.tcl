# Recreate the archived Arty project from its source block design and generated Rocket RTL.
proc create_carot_design {} {
    if {[version -short] ne "2023.2"} {error "This block design requires Vivado 2023.2"}
    set root $::env(CAROT_ROOT)
    set soc $::env(CAROT_SOC)
    set synthesis_rtl [file normalize [file join $::env(CAROT_OUT) .. synthesis system-arty-a7-100t.v]]
    set vivado_board_name arty-a7-100t
    set name arty-a7-100t-riscv
    set proj [file normalize [file join [pwd] $name]]
    set board [file join $soc board arty-a7-100t]
    set_param board.repoPaths [list [file join $root upstream vivado-boards new board_files]]
    create_project -force $name $proj -part xc7a100tcsg324-1
    set cache [file join [pwd] ip-cache]
    file mkdir $cache
    config_ip_cache -use_cache_location $cache
    set_property board_part digilentinc.com:arty-a7-100:part0:1.1 [current_project]
    set_property ip_repo_paths [list [file join $root upstream vivado-library]] [current_project]
    update_ip_catalog
    set source_fileset [get_filesets sources_1]
    set constraint_fileset [get_filesets constrs_1]
    set previous [pwd]
    cd [file join $soc workspace rocket64b1]
    add_files -norecurse -fileset $source_fileset [list \
        rocket.vhdl $synthesis_rtl ../../uart/uart.v ../../sdc/sd_defines.h \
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
    foreach xci [glob -directory [file join $root hardware ip] */*.xci] {
        set ip [file join $dest ip [file tail [file dirname $xci]]]
        file mkdir $ip
        file copy -force $xci $ip
    }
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
    close_project
}
if {[catch {create_carot_design} message options]} {
    puts stderr [dict get $options -errorinfo]
    exit 1
}
exit 0
