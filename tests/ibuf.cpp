#include "VIBuf.h"

#include <cstdint>
#include <cstdio>

int main() {
    VIBuf ibuf;
    ibuf.clock = 0;
    ibuf.reset = 1;
    ibuf.io_kill = 0;
    ibuf.io_imem_valid = 0;
    ibuf.io_imem_bits_pc = 0;
    ibuf.io_imem_bits_btb_taken = 0;
    ibuf.io_imem_bits_btb_bridx = 0;
    ibuf.io_imem_bits_btb_entry = 0;
    ibuf.io_imem_bits_btb_bht_history = 0;
    ibuf.io_imem_bits_xcpt_pf_inst = 0;
    ibuf.io_imem_bits_xcpt_ae_inst = 0;
    ibuf.io_imem_bits_replay = 0;
    ibuf.io_inst_0_ready = 1;
    ibuf.eval();
    ibuf.clock = 1;
    ibuf.eval();
    ibuf.clock = 0;
    ibuf.reset = 0;
    ibuf.io_imem_valid = 1;

    // Changing the low two bits exercises instruction length detection after XOR.
    constexpr uint32_t key = 0x89abcdef;
    constexpr uint32_t addi = 0x00108093;
    constexpr uint32_t c_nop = 0x0001;
    constexpr uint32_t next_half = 0x527a0000;
    struct Vector {
        bool enabled;
        uint32_t fetched;
        uint32_t raw;
        uint32_t expanded;
        bool compressed;
    };
    const Vector vectors[] = {
        {false, addi, addi, addi, false},
        {true, addi ^ key, addi, addi, false},
        {false, next_half | c_nop, next_half | c_nop, 0x13, true},
        {true, next_half | (c_nop ^ (key & 0xffff)), next_half | c_nop, 0x13, true},
    };
    ibuf.io_isr_key = key;
    for (const auto &v : vectors) {
        ibuf.io_isr_enabled = v.enabled;
        ibuf.io_imem_bits_data = v.fetched;
        ibuf.eval();
        if (!ibuf.io_inst_0_valid || ibuf.io_inst_0_bits_rvc != v.compressed ||
            ibuf.io_inst_0_bits_raw != v.raw || ibuf.io_inst_0_bits_inst_bits != v.expanded) {
            std::fprintf(stderr, "Fetch 0x%08x produced raw 0x%08x, expanded 0x%08x, rvc=%u, valid=%u\n",
                         v.fetched, ibuf.io_inst_0_bits_raw, ibuf.io_inst_0_bits_inst_bits,
                         ibuf.io_inst_0_bits_rvc, ibuf.io_inst_0_valid);
            return 1;
        }
    }
    ibuf.final();
    std::puts("Rocket IBuf passed RV64 and RVC fetches with ISR enabled and disabled");
}
