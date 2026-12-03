# Synthesize and route the generated project. Keep completed IP runs when retrying.
proc synthesized {run} {
    set status [get_property STATUS $run]
    return [expr {[string match "*Complete*" $status] || $status eq "Using cached IP results"}]
}

proc build_carot {} {
    set out $::env(CAROT_OUT)
    set name arty-a7-100t-riscv
    open_project [file join [pwd] $name ${name}.xpr]
    set_param general.maxThreads 1
    if {![llength [get_runs -quiet riscv_RocketChip_0_synth_1]]} {
        create_ip_run [get_files riscv.bd]
    }
    foreach run [get_runs] {
        if {[regexp -nocase {error|failed|canceled} [get_property STATUS $run]] ||
            [file exists [file join [get_property DIRECTORY $run] .vivado.error.rst]]} {
            reset_run $run
        }
    }
    set rocket [get_runs -quiet riscv_RocketChip_0_synth_1]
    if {[llength $rocket] && ![synthesized $rocket]} {
        launch_runs $rocket -jobs 1
        wait_on_run $rocket
        if {![synthesized $rocket]} {
            error "Rocket synthesis failed: [get_property STATUS $rocket]"
        }
    }
    set impl [get_runs impl_1]
    if {[get_property PROGRESS $impl] ne "100%" || ![string match "write_bitstream Complete*" [get_property STATUS $impl]]} {
        launch_runs impl_1 -to_step write_bitstream -jobs 1
        wait_on_run impl_1
    }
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
