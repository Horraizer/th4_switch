    // The 4928 particle systems allocate through the title's library, then
    // call the mapped EndPush directly. BeginPush has no export here. Commit
    // the new suffix before ScratchPush rewinds the device. DrainPush orders
    // any earlier deferred methods and coordinates both readers.
    if (!g_push_begin) {
        const uint32_t start = Dev(kDevPush), end = a[0];
        if (g_scratch_push && start >= g_scratch_push && end > start &&
            end - g_scratch_push <= g_scratch_size && !((start | end) & 3)) {
            SetDev(kDevPush, end);
            d3d::DrainPush(start, end);
        }
        ScratchPush();
        return end;
    }
