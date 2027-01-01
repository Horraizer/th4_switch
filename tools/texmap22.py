"""Cache only the map node. Continue checking the full texture and its contents."""
import re

TABLE = "    std::unordered_map<uint64_t, Tex> textures_;"
HELPER = """    // Render thread only. Rehash keeps node addresses. Forget a
    // cached pointer before erasure in both failure and idle paths.
    struct TextureNode { uint64_t key; Tex* value; };
    TextureNode texture_nodes_[1024]{};
    TextureNode& TextureSlot(uint64_t key) {
        uint32_t h = uint32_t(key) ^ uint32_t(key >> 32);
        return texture_nodes_[(h * 2654435761u) >> 22];
    }
    Tex& LookupTexture(uint64_t key) {
        auto& n = TextureSlot(key);
        if (n.key == key && n.value) return *n.value;
        Tex& entry = textures_[key];
        n = {key, &entry};
        return entry;
    }
    void ForgetTexture(uint64_t key) {
        auto& n = TextureSlot(key);
        if (n.key == key) n.value = nullptr;
    }
"""
ANCHOR = "    StageMemo stage_memo_[4];\n"
BIND = "    Tex& tx = textures_[key];"
FAIL = "        textures_.erase(key);"
SWEEP = "            it = textures_.erase(it);"
OPS = ((ANCHOR, ANCHOR + HELPER),
       (BIND, "    Tex& tx = LookupTexture(key);"),
       (FAIL, "        ForgetTexture(key);\n" + FAIL),
       (SWEEP, "            ForgetTexture(it->first);\n" + SWEEP))


def deko(text, edit):
    if text.count(TABLE) != 1 or len(re.findall(r"\btextures_\b", text)) != 7:
        raise ValueError("Recheck all texture node lifetimes")
    if HELPER in text:
        if not all(text.count(new) == 1 for _, new in OPS):
            raise ValueError("Incomplete texture node cache")
        return text
    for old, new in OPS:
        if text.count(old) != 1 or new in text:
            raise ValueError("Recheck texture node operation")
        text = edit(text, old, new)
    return text
