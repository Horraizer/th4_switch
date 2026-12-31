// Exercise actual generated functions without a device, OS sound or game writes.
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <functional>
#include <future>
#include <memory>
#include <new>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
#include <sys/stat.h>
#include "render_cache.h"
#include "gpu/vertex.h"
#include "audio/audio.h"
#define LOGR(...) (void)sizeof(std::printf(__VA_ARGS__))
#define LOGE(...) (void)sizeof(std::printf(__VA_ARGS__))
#define LOGI(...) (void)sizeof(std::printf(__VA_ARGS__))
#define LOGD(...) (void)sizeof(std::printf(__VA_ARGS__))
#define LOG_FIRST(...) ((void)0)
namespace logx { inline constexpr bool kVerbose = false; }
namespace host {
int mode;
bool sharp;
int Antialiasing() { return mode; }
float Sharpness() { return sharp ? 1.f : 0.f; }
}
namespace vkshader { enum class Stage { Vertex, Pixel }; }
struct DkShader {};
static DkShader shader;
constexpr auto kSmaaHlsl = "smaa", kPostHlsl = "post";
uint64_t TickNs() { return 0; }
struct DekoBackend {
    const DkShader* smaa_shaders_[8]{};
    const DkShader* rcas_[2]{};
    bool smaa_failed_ = false;
    int made = 0;
    const DkShader* Module(const std::string&, const char*, vkshader::Stage, uint64_t&) {
        ++made;
        return &shader;
    }
    void SmaaShaders();
};
#include <post.inc>

void RenderPolicy() {
    for (int mode : {0,1,2}) for (bool sharp : {false,true}) {
        host::mode = mode;
        host::sharp = sharp;
        DekoBackend b;
        b.SmaaShaders();
        assert(b.made == (mode == 2 ? 6 : mode == 1 ? 2 : 0) + (sharp ? mode == 1 ? 1 : 2 : 0));
        for (int i = 0; i < 8; ++i) assert(!!b.smaa_shaders_[i] == (i < 6 ? mode == 2 : mode == 1));
        for (auto* entry : b.rcas_) assert(!!entry == sharp);
    }
    for (uint32_t interval : {1u,4u}) {
        struct {
            uint64_t frame=0, palette=0, sampled=0, sig=0;
            thps::GuestWrites writes;
        } t;
        uint64_t epoch=0, serial=0, palette=0, frame=0, color=8, sample=3;
        int locks=0, reads=0, full=0;
        auto upload = [&](bool same=true) {
            return thps::NeedsUpload(t, same, frame, palette, serial, interval, 0,
                [&] { ++locks; return epoch; }, [&] { ++reads; return sample; },
                [&](uint64_t e) { ++full; assert(e == epoch); return color; });
        };
        assert(upload(false) && !upload() && !locks && full == 1);
        ++serial;
        assert(!upload() && !upload() && locks == 1 && full == 1);
        epoch = ++serial;
        color = 12;
        assert(upload() && !upload() && full == 2);
        epoch = ++serial;
        assert(!upload() && full == 3);
        palette = 16;
        assert(upload() && full == 4);
        frame = 1;
        assert(!upload() && full == (interval == 1 ? 5 : 4));
        color = 13;
        frame = 2;
        ++sample;
        assert(upload());
        frame = 4;
        color = 44;
        assert(upload());
        assert((interval == 1 && !reads) || (interval == 4 && reads == 7));
    }
    thps::DrawBindings<gpu::Assembled> memo;
    gpu::Assembled a;
    a.buffer_count = 1;
    int x=1, y=2;
    auto hit = [&](int gen = 1) { return memo.Reuse(gen, &x, &y, a); };
    assert(!hit() && hit());
    a.buffers[0].stride = 24;
    assert(!hit() && hit());
    a.buffers[0].src = reinterpret_cast<const uint8_t*>(&x);
    assert(hit());
    a.elements[1].offset = 8;
    assert(!hit() && hit());
    a.regs = 1;
    assert(!hit() && hit());
    a.topology = gpu::Topology::Points;
    assert(!hit() && hit());
    assert(!hit(2) && hit(2));
    assert(!memo.Reuse(2, &y, &x, a));
    assert(!hit(0) && !hit(0) && !hit() && hit());
    memo.Reset();
    assert(!hit());
    std::puts("PASS pipeline, same-frame writes, interval 1/4, six AA/sharpness modes");
}

constexpr int AudioRendererOutputRate_48kHz=0, AudioDriverWaveBufState_Free=0, AudioDriverWaveBufState_Done=2;
constexpr int AUDREN_MEMPOOL_ALIGNMENT=4096, AUDREN_DEFAULT_DEVICE_NAME=1, PcmFormat_Int16=1, AUDREN_FINAL_MIX_ID=0;
using u8=uint8_t;
struct AudioRendererConfig { int output_rate, num_voices, num_effects, num_sinks, num_mix_objs, num_mix_buffers; };
struct AudioDriver {};
struct AudioDriverWaveBuf { int state; void* data_raw; size_t size; int start_sample_offset,end_sample_offset; };
int fail, calls, opened;
std::atomic<int> ticks, fallback;
#define R_FAILED(x) ((x) != 0)
int audrenInitialize(const AudioRendererConfig*) { if (fail == 1) return 1; ++opened; return 0; }
void audrenExit() { --opened; }
int audrvCreate(AudioDriver*,const AudioRendererConfig*,int) { if (fail == 2) return 1; ++opened; return 0; }
void audrvClose(AudioDriver*) { --opened; }
void* memalign(size_t, size_t n) { return fail == 3 ? nullptr : std::malloc(n); }
int audrvMemPoolAdd(AudioDriver*,void*,size_t) { return fail == 4 ? -1 : 0; }
bool audrvMemPoolAttach(AudioDriver*,int) { return fail != 5; }
int audrvDeviceSinkAdd(AudioDriver*,int,int,const u8*) { return fail == 6 ? -1 : 0; }
int audrvUpdate(AudioDriver*) { return fail == 7 || (fail == 11 && ++calls == 2); }
bool audrvVoiceInit(AudioDriver*,int,int,int,int) { return fail != 8; }
int audrenStartAudioRenderer() { return fail == 9; }
void audrenStopAudioRenderer() {}
void audrvVoiceStop(AudioDriver*,int) {}
void audrvVoiceStart(AudioDriver*,int) {}
bool audrvVoiceIsPlaying(AudioDriver*,int) { return true; }
void audrvVoiceSetDestinationMix(AudioDriver*,int,int) {}
void audrvVoiceSetMixFactor(AudioDriver*,int,float,int,int) {}
void armDCacheFlush(void*,size_t) {}
void fnr3_place_thread(int) {}
bool audrvVoiceAddWaveBuf(AudioDriver*,int,AudioDriverWaveBuf*) { return fail != 10; }
void audrenWaitFrame() { std::this_thread::sleep_for(std::chrono::milliseconds(1)); }
#include <audio.inc>

void AudioPolicy() {
    float in[audio::kBlock*2];
    int16_t out[audio::kBlock*2];
    for (size_t i = 0; i < std::size(in); ++i) in[i] = std::clamp((int(i)-480)/300.f,-1.f,1.f);
    audio::ToPcm(in,out);
    for (size_t i = 0; i < std::size(out); ++i)
        assert(out[i] == int16_t(std::clamp(in[i], -1.f, 1.f) * 32767.f));
    for (fail=0; fail<=11; ++fail) {
        calls = 0;
        ticks = fallback = 0;
        audio::StartOutput([](float* p, uint32_t n) {
            assert(n==480);
            std::fill_n(p, 2*n, 0.f);
            if (!audio::started) ++fallback;
            ++ticks;
        });
        for (int i=0; i<1000 && (fail ? fallback.load() : ticks.load())<3; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        audio::StopOutput();
        assert(!audio::g_running && !audio::g_pool && opened==0);
        assert(ticks >= 3 && (fail ? fallback >= 3 : fallback == 0));
    }
    std::puts("PASS PCM equivalence and silent clock on 11 injected driver failures");
}

namespace fs = std::filesystem;
using Args = std::array<uint32_t,10>;
std::array<uint8_t, 1<<18> memory;
uint8_t* HostPtr(uint32_t at) { assert(at < memory.size()); return memory.data()+at; }
void W64(uint32_t at, uint64_t v) { std::memcpy(HostPtr(at), &v, 8); }
void W32(uint32_t at, uint32_t v) { std::memcpy(HostPtr(at), &v, 4); }
void W16(uint32_t at, uint16_t v) { std::memcpy(HostPtr(at), &v, 2); }
uint32_t R32(uint32_t at) { uint32_t v; std::memcpy(&v,HostPtr(at),4); return v; }
uint64_t R64(uint32_t at) { uint64_t v; std::memcpy(&v,HostPtr(at),8); return v; }
template<class T> T& G(uint32_t at) { return *reinterpret_cast<T*>(HostPtr(at)); }
constexpr uint32_t kTextureState=0x2000, kRenderState=0x4000, kStageStates=32;
gpu::State g_state;
#include <deferred.inc>
void Deferred() {
    for (uint32_t i=0; i<g_state.rs.size(); ++i) W32(kRenderState + 4*i, 100+i);
    for (uint32_t i=0; i<128; ++i) W32(kTextureState + 4*i, 200+i);
    SyncDeferred();
    for (uint32_t i=0; i<g_state.rs.size(); ++i)
        assert(g_state.rs[i] == (i>=gpu::kRsDeferredFirst && i<gpu::kRsComplexFirst ? 100+i : 0));
    for (uint32_t s=0; s<4; ++s)
        for (uint32_t i=0; i<g_state.tss[s].size(); ++i)
            assert(g_state.tss[s][i] == (i<gpu::kTssBumpEnvMat00 ? 200+32*s+i : 0));
    std::puts("PASS deferred registers and untouched complex states");
}
constexpr uint32_t kGamepadType=1;
std::mutex g_ports_lock;
namespace mem {
int freed;
uint32_t AllocSystem(int) { return 23; }
void FreeSystem(uint32_t) { ++freed; }
}
namespace input {
struct Pad {
    bool connected;
    uint16_t buttons;
    uint8_t analog[8];
    int lx, ly, rx, ry;
};
std::function<void()> onpoll;
Pad Poll(int) { if (onpoll) onpoll(); Pad p{}; p.connected=true; p.buttons=123; return p; }
}
#define HLE_STDCALL(name, count) uint32_t name(const Args& a)
#include <input.inc>
void Handles() {
    uint32_t h = XInputOpen({kGamepadType,0});
    input::onpoll = [&] { XInputClose({h}); };
    assert(XInputGetState({h,512}) == 6 && g_handles.empty());
    XInputClose({h});
    assert(mem::freed == 1);
    h = XInputOpen({kGamepadType,1});
    input::onpoll = [&] { XInputClose({h}); assert(XInputOpen({kGamepadType,1}) == h); };
    assert(XInputGetState({h,512}) == 6 && g_handles.at(h).packet == 0);
    input::onpoll = {};
    assert(XInputGetState({h,512}) == 0 && R32(512)==1);
    assert(XInputGetState({h,512}) == 0 && R32(512)==1);
    std::puts("PASS input closed or re-opened during Poll");
}

enum class ObjType { File };
struct Object { explicit Object(ObjType) {} virtual ~Object() = default; };
struct Disc {
    struct Entry { size_t size; bool dir=false; std::string name{}; std::vector<Entry> children{}; };
    uint64_t Time() { return 0; };
    std::atomic<int> reads{};
    std::atomic<bool> busy{}, release{};
    std::size_t Read(const Entry& e, size_t at, void* dst, size_t n) {
        ++reads;
        assert(at <= e.size);
        if (e.size == 4000) {
            busy = true;
            while (!release) std::this_thread::yield();
        }
        n = std::min(n, e.size-at);
        for (size_t i=0; i<n; ++i) static_cast<uint8_t*>(dst)[i] = uint8_t((at+i)*71);
        return n;
    }
} disc;
Disc* MountedDisc() { return &disc; }
void ForgetGameStats(const std::string&);
struct Target { bool disc; const Disc::Entry* entry; std::string host; };
Target Resolve(const std::string&,uint32_t) { return {false,nullptr,"test.bin"}; }
#include <file.inc>
std::array<File,5> handles;
File* FileFromHandle(uint32_t h) { return h < handles.size() ? &handles[h] : nullptr; }
std::string ReadAnsiString(int) { return {}; }
std::string ResolvePath(const std::string&,int) { return {}; }
void IoStatus(uint32_t s, uint32_t result, uint32_t n) { W32(s,result); W32(s+4,n); }
void SetEvent(File&) {}
void ResetEvent(File&) {}
void Complete(uint32_t,uint32_t,uint32_t,uint32_t) {}
void Seek(FILE* fp, size_t pos) { std::fseek(fp, long(pos), SEEK_SET); }
constexpr uint32_t kSuccess=0, kPending=1, kEndOfFile=2, kInvalidHandle=3, kAccessDenied=4,
                   kObjectPathNotFound=5, kInvalidParameter=6;
int size_queries = 0;
bool fail_size = false;
constexpr uint32_t kUnsuccessful = 7;
constexpr uint32_t kBufferTooSmall = 8, kNoMoreFiles = 9, kNoSuchFile = 10, kObjectNameNotFound = 11;
bool fail_flush, fail_resize;
int TestFlush(FILE* fp) { return fail_flush ? EOF : std::fflush(fp); }
uint64_t TestFileSize(const std::string& p, std::error_code& ec) {
    ++size_queries;
    if (fail_size) { ec = std::make_error_code(std::errc::io_error); return uint64_t(-1); }
    return fs::file_size(p, ec);
}
int TestFstat(int fd, struct stat* st) {
    ++size_queries;
    if (fail_size) { errno = EIO; return -1; }
    return ::fstat(fd,st);
}
int fake_truncate(const wchar_t* p, off_t n) {
    if (fail_resize) { errno = EACCES; return -1; }
    std::error_code ec;
    fs::resize_file(fs::path(p),n,ec);
    return ec ? -1 : 0;
}
#define KERNEL_EXPORT(id,name,count) uint32_t name(const Args& a)
#ifdef TEST_SWITCH
#define __SWITCH__
#define truncate fake_truncate
#endif
#include <stat.inc>
#include <io.inc>
#ifdef TEST_SWITCH
#undef __SWITCH__
#undef truncate
#endif

void Files() {
#ifdef TEST_SWITCH
    {
        TransferScratch a,b,c;
        auto* first=a.Get(16384);
        auto* second=b.Get(32768);
        auto* third=c.Get(65536);
        assert(first && second && third && first!=second && first!=third && second!=third);
        assert(a.Get(8)==first && b.Get(1)==second && c.Get(42)==third);
        first[16383]=1; second[32767]=2; third[65535]=3;
        assert(!a.Get(0) && !a.Get((1u<<20)+1));
        assert(first[16383]==1 && second[32767]==2 && third[65535]==3);
    }
    {
        TransferScratch next;
        auto* p=next.Get(16384);
        assert(p && p[16383]==1);
        assert(next.Get(1u<<20));
    }
    std::puts("PASS simultaneous transfer buffers, overflow, reuse and limits");
#endif
    Disc::Entry small{4000}, wad{(3u<<20)+11};
    handles[0].entry = handles[1].entry = &small;
    handles[2].entry = &wad;
    auto read = [](unsigned h, unsigned pos, unsigned len) {
        const uint32_t iosb = 1024+64*h, dest = 4096+h*40000;
        W32(iosb+8,pos);
        uint32_t result = Transfer({h,0,0,0,iosb,dest,len,iosb+8},false,0);
        uint32_t n = std::min(len,uint32_t(handles[h].entry->size)-pos);
        assert(result == (n ? handles[h].async ? kPending : kSuccess : kEndOfFile));
        assert(R32(iosb) == (n ? kSuccess : kEndOfFile) && R32(iosb+4)==n);
        for (unsigned i=0; i<n; ++i) assert(*HostPtr(dest+i) == uint8_t((pos+i)*71));
    };
    auto slow = std::async(std::launch::async,[&]{ read(0,3,1024); });
    while (!disc.busy) std::this_thread::yield();
    auto other = std::async(std::launch::async,[&]{ read(2,0,8192); });
    assert(other.wait_for(std::chrono::seconds(2)) == std::future_status::ready);
    disc.release=true;
    slow.get();
    other.get();
    read(1,0,4000);
    assert(handles[0].small == handles[1].small && handles[0].small && disc.reads==2);
    read(0,3989,30);
    read(0,4000,1);
    handles[2].async = true;
    for (unsigned i=1; i<=16; ++i) read(2,8192*i,8192);
    assert(handles[2].small_checked && !handles[2].small && disc.reads==3);
    read(2,wad.size-11,8192);
    read(2,wad.size,8192);
    auto& save = handles[3];
    save.xbox = "E:\\test";
    save.host="test.bin";
    save.fp=std::fopen("test.bin","wb+");
    assert(save.fp);
    assert(std::fwrite("12345678",1,8,save.fp)==8);
    W32(32,4);
    assert(NtSetInformationFile({3,96,32,8,20})==0);
    assert(fs::file_size("test.bin")==4 && !R32(96));
    size_queries = 0;
    for (auto cls : {5u,34u}) {
        assert(NtQueryInformationFile({3,96,2048,56,cls}) == kSuccess);
        assert(!R32(96) && R64(2048+(cls==5 ? 8 : 40)) == 4);
        fail_size=true;
        assert(NtQueryInformationFile({3,96,2048,56,cls}) == kUnsuccessful);
        assert(R32(96)==kUnsuccessful && !R32(100));
        for (auto other : {14u,16u,22u})
            assert(NtQueryInformationFile({3,96,2048,56,other}) == kSuccess);
        fail_size=false;
    }
    assert(size_queries==4);
    assert(NtFlushBuffersFile({3,96}) == kSuccess);
    fail_flush=true;
    assert(NtFlushBuffersFile({3,96}) == kUnsuccessful && R32(96)==kUnsuccessful);
    fail_flush=false;
    assert(NtFlushBuffersFile({99,96}) == kInvalidHandle && R32(96)==kInvalidHandle);
    handles[4].dir=true;
    handles[4].listed=true;
    handles[4].entries.emplace_back("test.bin");
    assert(NtQueryDirectoryFile({4,0,0,0,96,2048,16,1}) == kBufferTooSmall && !handles[4].next);
#ifndef TEST_SWITCH
    std::error_code error;
    fail_size=true;
    g_game_root="test.bin";
    assert(HostSize("test.bin",error)==uint64_t(-1) && error == std::errc::io_error);
    assert(NtQueryFullAttributesFile({128,2048}) == kUnsuccessful);
    assert(NtQueryDirectoryFile({4,0,0,0,96,2048,256,1}) == kUnsuccessful && !handles[4].next);
    fail_size=false;
    assert(HostSize("test.bin",error)==4 && !error);
    g_game_root.clear();
#endif
    assert(NtQueryFullAttributesFile({128,2048}) == kSuccess && R64(2048+40)==4);
    assert(NtQueryDirectoryFile({4,0,0,0,96,2048,256,1}) == kSuccess && handles[4].next==1);
    assert(R64(2048+40)==4 && !std::memcmp(HostPtr(2048+64),"test.bin",8));
    std::puts("PASS OS size failure, stat retry, flush failure and directory retry");
    std::puts("PASS class 5/34 failed size reads and metadata-only paths");
    W32(32,2);
#ifdef TEST_SWITCH
    fail_resize=true;
#else
    save.host="missing.bin";
#endif
    assert(NtSetInformationFile({3,96,32,8,20})==kAccessDenied);
    assert(fs::file_size("test.bin")==4 && R32(96)==kAccessDenied && R32(100)==0);
    assert(NtSetInformationFile({0,96,32,8,20})==kAccessDenied);
    std::puts("PASS read-ahead, concurrent files, EOF, pending, size and error IOSB");
}

int main() {
    Deferred();
    RenderPolicy();
    AudioPolicy();
    Handles();
    Files();
}
