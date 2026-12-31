"""Reuse the submission lock for free batches."""

def runtime(path, source, edit):
    if path != "gpu/render_thread.cpp":
        return source

    def patch(old, new):
        nonlocal source
        if source.count(old) != 1:
            raise ValueError("Unexpected queue anchor: " + old)
        source = edit(source, old, new)

    patch("""            if (free_.empty()) {
                b = new Batch;
            } else {
                b = free_.back();
                free_.pop_back();
            }
        }
""", """            b = TakeFreeLocked();
        }
        return StartBatch(b ? b : new Batch);
    }

    Batch* TakeFreeLocked() {
        if (free_.empty()) return nullptr;
        Batch* b = free_.back();
        free_.pop_back();
        return b;
    }

    Batch* StartBatch(Batch* b) {
""")
    patch("""        uint64_t id = cur_->id;
        {
            std::lock_guard lock(m_);
            queue_.push_back(cur_);
        }
        cv_.notify_one();
        cur_ = NewBatch();""", """        uint64_t id = cur_->id;
        Batch* next;
        {
            std::lock_guard lock(m_);
            queue_.push_back(cur_);
            next = TakeFreeLocked();
        }
        cv_.notify_one();
        // On an empty pool allow a newly recycled batch before allocating.
        cur_ = next ? StartBatch(next) : NewBatch();""")
    return source
