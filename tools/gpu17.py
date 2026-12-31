"""Skip impossible render-target lookups. Positive hints still require an exact find."""
import re

MAP = "    std::unordered_map<uint64_t, Target> targets_;"
BITS = """    // A removed target may share a bit with a live one. Only clear
    // this filter with the entire map. Stale bits just cost a find.
    struct TargetBits {
        uint64_t words[4]{};
        static unsigned Index(uint64_t key) { return unsigned((key * 0x9E3779B97F4A7C15ull) >> 56); }
        void Add(uint64_t key) {
            unsigned i = Index(key);
            words[i >> 6] |= 1ull << (i & 63);
        }
        bool Maybe(uint64_t key) const {
            unsigned i = Index(key);
            return (words[i >> 6] >> (i & 63)) & 1;
        }
    } target_bits_;
"""
ADD = "    Target& ref = targets_[key];"
CLEAR = "    targets_.clear();"
OLD = """    auto tit = targets_.find(TargetMapKey(d.data, fi.depth));
    if (tit != targets_.end() && !d.cube && d.depth == 1 && !fi.compressed)
        return BindTargetTexture(s, stage, d, tit->second, true, stages);"""
NEW = """    if (!fi.compressed && !d.cube && d.depth == 1) {
        const uint64_t key = TargetMapKey(d.data, fi.depth);
        if (target_bits_.Maybe(key)) {
            auto tit = targets_.find(key);
            if (tit != targets_.end())
                return BindTargetTexture(s, stage, d, tit->second, true, stages);
        }
    }"""
OPS = ((MAP, BITS + MAP), (ADD, ADD + "\n    target_bits_.Add(key);"),
       (CLEAR, CLEAR + "\n    target_bits_ = {};"), (OLD, NEW))


def deko(text, edit, reverse=False):
    applied = BITS in text
    if len(re.findall(r"\btargets_\b", text)) != 24 or text.count("targets_[") != 1:
        raise ValueError("Recheck render-target insertion paths")
    for a, b in OPS:
        if text.count(b) != int(applied) or (not applied and text.count(a) != 1):
            raise ValueError("Recheck target filter anchors")
    if applied != reverse:
        return text
    for a, b in OPS:
        text = edit(text, b, a) if reverse else edit(text, a, b)
    return text
