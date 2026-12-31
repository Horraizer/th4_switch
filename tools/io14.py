"""Avoid a dynamically initialized TLS vector on short-lived I/O threads."""

SCRATCH = """#ifdef __SWITCH__
// The guest mapping is not a valid IPC buffer. Cache two independent heap
// blocks, bounded at 2 MiB total. A concurrent third reader owns a private
// block. No shared lock is held across the read, write or guest copy.
class TransferScratch {
    struct Slot {
        std::atomic_flag busy = ATOMIC_FLAG_INIT;
        std::unique_ptr<uint8_t[]> bytes;
        size_t capacity = 0;
    };
    Slot local_;
    Slot* slot_ = nullptr;
public:
    TransferScratch() = default;
    TransferScratch(const TransferScratch&) = delete;
    TransferScratch& operator=(const TransferScratch&) = delete;
    ~TransferScratch() {
        if (slot_ && slot_ != &local_) slot_->busy.clear(std::memory_order_release);
    }
    uint8_t* Get(uint32_t size) {
        if (!size || size > (1u << 20)) return nullptr;
        if (!slot_) {
            static Slot pool[2];
            slot_ = &local_;
            for (auto& entry : pool) {
                if (!entry.busy.test_and_set(std::memory_order_acquire)) {
                    slot_ = &entry;
                    break;
                }
            }
        }
        if (size > slot_->capacity) {
            auto* p = new (std::nothrow) uint8_t[size];
            if (!p) return nullptr;
            slot_->bytes.reset(p);
            slot_->capacity = size;
        }
        return slot_->bytes.get();
    }
};
#endif

"""


def runtime(path, text, edit):
    if path != "kernel/files.cpp":
        return text
    text = "#include <atomic>\n#include <new>\n" + text
    anchor = "// pages is the FILE_SEGMENT_ELEMENT array"
    text = edit(text, anchor, SCRATCH + anchor)
    anchor = "    while (!cached && !ahead && n < len) {"
    text = edit(text, anchor, "#ifdef __SWITCH__\n    TransferScratch scratch;\n#endif\n" + anchor)
    a = text.index("        static thread_local std::vector<uint8_t> bounce;")
    b = text.index("#else", a)
    old = text[a:b]
    if old.count("bounce.data()") != 5:
        raise ValueError("Recheck Switch file transfers")
    return edit(text, old, """        chunk = std::min<uint32_t>(chunk, 1u << 20);
        uint8_t* bounce = scratch.Get(chunk);
        if (!bounce) {
            f->pos = pos + n;
            return Finish(*f, kUnsuccessful, n, event, apc, apc_ctx, iosb);
        }
""" + old[old.index("        if (write)"):].replace("bounce.data()", "bounce"))
