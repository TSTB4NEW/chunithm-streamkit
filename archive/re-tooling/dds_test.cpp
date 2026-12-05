#include "dds.h"
#include <cstdio>
#include <vector>

int main(int argc, char** argv) {
    if (argc < 3) { printf("usage: dds_test in.dds out.png\n"); return 1; }
    FILE* f = fopen(argv[1], "rb");
    if (!f) { printf("open fail\n"); return 2; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    std::vector<uint8_t> d((size_t)n);
    if (fread(d.data(), 1, d.size(), f) != d.size()) { fclose(f); return 2; }
    fclose(f);

    csk::dds::Image img;
    if (!csk::dds::Decode(d.data(), d.size(), img)) { printf("decode fail\n"); return 3; }
    csk::dds::Downscale(img, 200);
    std::vector<uint8_t> png = csk::dds::EncodePng(img);
    FILE* o = fopen(argv[2], "wb");
    if (!o) return 4;
    fwrite(png.data(), 1, png.size(), o);
    fclose(o);
    printf("ok %ux%u -> %zu bytes\n", img.w, img.h, png.size());
    return 0;
}
