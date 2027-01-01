"""Resolve replay offsets at compile time and simplify generation tests."""

PATH = "gpu/render_thread.cpp"

OFFSETS = """                static const size_t vsc_at = size_t(reinterpret_cast<const uint8_t*>(&state_.vsc) - s),
                                    vsc_end = vsc_at + sizeof(state_.vsc);
                static const size_t streams_at = size_t(reinterpret_cast<const uint8_t*>(&state_.streams) - s),
                                    streams_end = streams_at + sizeof(state_.streams);"""
LAYOUT = """                // Compute fixed offsets without four local static guards per command.
                static_assert(std::is_standard_layout_v<State>);
                constexpr size_t vsc_at = offsetof(State, vsc), vsc_end = vsc_at + sizeof(State::vsc);
                constexpr size_t streams_at = offsetof(State, streams), streams_end = streams_at + sizeof(State::streams);
                static_assert(streams_end < vsc_at);"""

LOOP = """                for (const uint8_t *p = data, *next; p < data + c.size; p = next) {"""
LIMIT = """                const uint8_t* const stop = data + c.size;
                for (const uint8_t *p = data, *next; p < stop; p = next) {"""

FLAGS = """                    vsc_changed |= lo < vsc_end && hi > vsc_at;
                    other_changed |= !(lo >= vsc_at && hi <= vsc_end) && !(lo >= streams_at && hi <= streams_end);"""
SPLIT = """                    // Anything ending in or before streams cannot overlap VSC.
                    // Anything ending later cannot be contained in streams.
                    if (hi <= streams_end) {
                        other_changed |= lo < streams_at;
                    } else {
                        vsc_changed |= lo < vsc_end && hi > vsc_at;
                        other_changed |= lo < vsc_at || hi > vsc_end;
                    }"""

OPS = ((OFFSETS, LAYOUT), (LOOP, LIMIT), (FLAGS, SPLIT))


def runtime(path, text, edit, reverse=False):
    if path != PATH:
        return text
    start = text.index("            case Op::State: {")
    end = text.index("            case Op::Lists:", start)
    body = text[start:end]
    ops = [(b, a) if reverse else (a, b) for a, b in OPS]
    counts = [(body.count(a), body.count(b)) for a, b in ops]
    if counts == [(0, 1)] * len(ops):
        return text
    if counts != [(1, 0)] * len(ops):
        raise ValueError("Changed state replay layout")
    for a, b in ops:
        body = edit(body, a, b)
    return text[:start] + body + text[end:]
