#include <chrono>
#include <cstdio>
#include <fstream>
#include <thread>
#include "app/app.h"
#include "harness.h"
#include "core/log.h"
#include "image_symbols.h"
#include "kernel/kernel.h"

void ExitGame(X86Context&, uint8_t*) {
    logx::Flush();
    std::_Exit(2);
}

int main(int argc, char** argv) {
    extern int CheckParticlePackets();
    if (argc == 2 && std::string(argv[1]) == "--particles") return CheckParticlePackets();
    if (argc != 3) return 2;
    std::filesystem::create_directories("logs");
    logx::Init("logs", app::kGame.log);
    app::Load();
    if (std::string(argv[1]) == "--check-game") {
        app::GameFiles files;
        bool accepted = app::FindGame(files);
        logx::Flush();
        std::fprintf(stderr, "FindGame %d size %zu\n", accepted, files.xbe.size());
        std::_Exit(accepted ? 0 : 4);
    }
    std::string game(argv[1]);
    std::ifstream f(game + "/" + IMAGE_XBE, std::ios::binary);
    std::vector<uint8_t> xbe((std::istreambuf_iterator<char>(f)), {});
    if (!kernel::Boot(std::move(xbe), IMAGE_XBE, game, (app::ExeDir() / "hdd").string())) return 1;
    const char* requested = std::getenv("THPS_FRAME_TARGET");
    const unsigned goal = requested ? unsigned(std::atoi(requested)) : 0;
    for (int i = 0; i < std::atoi(argv[2]); ++i) {
        std::this_thread::sleep_for(std::chrono::seconds(1));
        logx::Flush();
        if (goal && harness::g_frames.load() >= goal) break;
    }
    const auto count = harness::g_frames.load();
    std::fprintf(stderr, "test result: %llu presents\n", static_cast<unsigned long long>(count));
    std::fflush(stderr);
    std::_Exit(count >= 60 ? 0 : 3);
}
namespace audio { void StopOutput() {} }
