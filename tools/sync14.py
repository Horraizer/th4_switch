"""Only signal a batch or a fence when the peer may actually be asleep."""

FIELDS = """    // Guarded by m_, the same mutex as both condition predicates.
    bool render_waiting_ = false;
    uint64_t first_completion_ = 0;
"""

CHANGES = (
    ("    std::condition_variable cv_, done_cv_;", FIELDS + "    std::condition_variable cv_, done_cv_;"),
    ("""        Batch* next;
        {
            std::lock_guard lock(m_);
            queue_.push_back(cur_);""", """        Batch* next;
        bool wake;
        {
            std::lock_guard lock(m_);
            wake = render_waiting_ && queue_.empty();
            queue_.push_back(cur_);"""),
    ("        cv_.notify_one();", "        if (wake) cv_.notify_one();"),
    ("            done_cv_.wait(lock, [&] { return done_.load() >= id; });",
     """            done_cv_.wait(lock, [&] {
                if (done_.load() >= id) return true;
                // Wake only at the first requested fence. Later waiters
                // recheck done_ and rearm here under the same mutex.
                if (!first_completion_ || id < first_completion_) first_completion_ = id;
                return false;
            });"""),
    ("                cv_.wait(lock, [&] { return stop_ || !queue_.empty(); });",
     """                if (!stop_ && queue_.empty()) {
                    render_waiting_ = true;
                    cv_.wait(lock, [&] { return stop_ || !queue_.empty(); });
                    render_waiting_ = false;
                }"""),
    ("""            b->ps.clear();
            {
                std::lock_guard lock(m_);
                free_.push_back(b);
                done_.store(id);
            }
            done_cv_.notify_all();""",
     """            b->ps.clear();
            bool wake;
            {
                std::lock_guard lock(m_);
                free_.push_back(b);
                done_.store(id);
                wake = first_completion_ && id >= first_completion_;
                if (wake) first_completion_ = 0;
            }
            if (wake) done_cv_.notify_all();"""),
)


def runtime(path, text, edit):
    if path == "gpu/render_thread.cpp":
        for before, after in CHANGES:
            if text.count(before) != 1:
                raise ValueError("Unexpected queue synchronization")
            text = edit(text, before, after)
    return text
