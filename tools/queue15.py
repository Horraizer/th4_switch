"""Reuse the recycle lock to take the next batch or enter the idle wait."""

START = """            {
                std::unique_lock lock(m_);
                if (!stop_ && queue_.empty()) {
                    render_waiting_ = true;
                    cv_.wait(lock, [&] { return stop_ || !queue_.empty(); });
                    render_waiting_ = false;
                }
                if (queue_.empty()) break;
                b = queue_.front();
                queue_.pop_front();
            }
"""
END = """            bool wake;
            {
                std::lock_guard lock(m_);
                free_.push_back(b);
                done_.store(id);
                wake = first_completion_ && id >= first_completion_;
                if (wake) first_completion_ = 0;
            }
            if (wake) done_cv_.notify_all();
        }
        std::lock_guard lock(m_);
        exited_ = true;
        done_cv_.notify_all();
"""
TAKE = """            std::unique_lock lock(m_);
            for (;;) {
                if (!stop_ && queue_.empty()) {
                    render_waiting_ = true;
                    cv_.wait(lock, [&] { return stop_ || !queue_.empty(); });
                    render_waiting_ = false;
                }
                if (queue_.empty()) {
                    exited_ = true;
                    done_cv_.notify_all();
                    return;
                }
                b = queue_.front();
                queue_.pop_front();
                lock.unlock();
"""
RECYCLE = """                // Publish each completion after execution and all releases.
                // Reuse this lock for the next FIFO pop or atomic wait.
                lock.lock();
                free_.push_back(b);
                done_.store(id);
                if (first_completion_ && id >= first_completion_) {
                    first_completion_ = 0;
                    lock.unlock();
                    done_cv_.notify_all();
                    break;
                }
                // Poll only outside the lock and only if there is no work.
                if (queue_.empty() && g_render_spin_us.load(std::memory_order_relaxed)) break;
            }
        }
"""

def change(text, reverse=False):
    a,b,c,d=(TAKE,RECYCLE,START,END) if reverse else (START,END,TAKE,RECYCLE)
    if text.count(a)!=1 or text.count(b)!=1:
        raise ValueError("Recheck render worker and sync14")
    i=text.index(a)
    j=text.index(b,i)+len(b)
    body=text[i+len(a):j-len(b)]
    if body.count("Execute(*b, c)")!=1 or not body.endswith("b->ps.clear();\n"):
        raise ValueError("Recheck batch cleanup")
    def indent(line):
        if line.startswith("#") or not line.strip():
            return line
        return line[4:] if reverse else "    "+line
    return text[i:j],c+"".join(map(indent,body.splitlines(True)))+d

def runtime(path,text,edit):
    if path=="gpu/render_thread.cpp":
        return edit(text,*change(text))
    return text
