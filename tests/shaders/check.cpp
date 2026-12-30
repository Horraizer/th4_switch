#include <algorithm>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <vector>
#include <regex>
#include "core/log.h"
#include "vk_shader.h"
#include "dk_glsl.h"
#include "gpu/shaders.h"
#include "uam_api.h"

namespace fs = std::filesystem;
int main(int argc, char** argv) {
    if (argc != 3 || !fs::is_directory(argv[1]) || fs::exists(argv[2])) return 2;
    fs::path dest(argv[2]);
    vkshader::Init(dest);
    uam::init(true);
    std::vector<fs::path> files;
    for (auto& e : fs::directory_iterator(argv[1])) if (e.path().extension() == ".hlsl") files.push_back(e.path());
    std::sort(files.begin(), files.end());
    int vs = 0, ps = 0, failed = 0;
    for (auto& path : files) {
        const std::string name = path.filename().string();
        std::smatch m;
        if (!std::regex_match(name, m, std::regex("([0-9a-f]{16})\\.([vp])\\.([a-z0-9_]+)\\.hlsl"))) return 3;
        const bool vertex = m[2] == "v";
        const std::string entry = m[3];
        std::ifstream f(path, std::ios::binary);
        std::string src((std::istreambuf_iterator<char>(f)), {});
        const uint64_t seed = gpu::Hash(entry.data(), entry.size(), vertex ? 1 : 2);
        const uint64_t hash = gpu::Hash(src.data(), src.size(), seed);
        if (hash != std::stoull(m[1], nullptr, 16) || src.empty()) return 4;
        std::vector<uint32_t> spv;
        if (!vkshader::Compile(src, entry.c_str(), vertex ? vkshader::Stage::Vertex : vkshader::Stage::Pixel, hash, spv)) {
            std::fprintf(stderr, "FAIL %s SPIR-V\n", name.c_str());
            failed++;
            continue;
        }
        const auto g = dkglsl::FromSpirv(spv);
        if (g.text.empty() || g.stage != (vertex ? dkglsl::Stage::Vertex : dkglsl::Stage::Pixel)) {
            std::fprintf(stderr, "FAIL %s GLSL %s\n", name.c_str(), g.error.c_str());
            failed++;
            continue;
        }
        auto r = uam::compile(vertex ? uam::Stage::Vertex : uam::Stage::Fragment, g.text.c_str());
        if (!r.ok || r.dksh.size() < 32 || std::memcmp(r.dksh.data(), "DKSH", 4) != 0) {
            std::fprintf(stderr, "FAIL %s DKSH %s\n", name.c_str(), r.log.c_str());
            failed++;
            continue;
        }
        std::ofstream out(dest / (m[1].str() + "_2.dk2"), std::ios::binary);
        out.write(reinterpret_cast<const char*>(r.dksh.data()), r.dksh.size());
        if (!out || !fs::exists(dest / (m[1].str() + "_2.spv"))) return 5;
        if (vertex) vs++;
        else ps++;
        std::printf("OK %s %zu bytes\n", name.c_str(), r.dksh.size());
    }
    uam::shutdown();
    std::printf("DKSH vertex %d pixel %d failed %d\n", vs, ps, failed);
    return vs && ps && !failed && files.size() > 15 ? 0 : 1;
}
