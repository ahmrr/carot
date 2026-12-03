#include "VTLROM.h"

#include <cstdint>
#include <cstdio>
#include <fstream>

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    std::ifstream reference(argv[1], std::ios::binary);
    VTLROM rom;
    for (uint32_t i = 0; i < 8192; ++i) {
        uint8_t bytes[8];
        if (!reference.read(reinterpret_cast<char *>(bytes), sizeof(bytes))) return 1;
        uint64_t expected = 0;
        for (unsigned b = 0; b < 8; ++b) {
            expected |= static_cast<uint64_t>(bytes[b]) << (8 * b);
        }
        for (uint32_t page = 0; page < 2; ++page) {
            rom.auto_in_a_bits_address = (page << 16) | (i << 3) | (i & 7);
            rom.auto_in_a_valid = i & 1;
            rom.auto_in_d_ready = (i >> 1) & 1;
            rom.auto_in_a_bits_size = i & 3;
            rom.auto_in_a_bits_source = i & 1023;
            rom.eval();
            if (rom.auto_in_d_bits_data != expected ||
                rom.auto_in_a_ready != rom.auto_in_d_ready ||
                rom.auto_in_d_valid != rom.auto_in_a_valid ||
                rom.auto_in_d_bits_size != rom.auto_in_a_bits_size ||
                rom.auto_in_d_bits_source != rom.auto_in_a_bits_source) {
                std::fprintf(stderr, "Boot ROM mismatch at input address 0x%x\n", rom.auto_in_a_bits_address);
                return 1;
            }
        }
    }
    rom.final();
    if (reference.peek() != std::ifstream::traits_type::eof()) return 1;
    std::puts("All 8192 boot ROM words and TileLink response signals passed RTL simulation");
}
