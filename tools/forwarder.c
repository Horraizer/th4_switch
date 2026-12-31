// A small hbmenu shortcut. Leave loading, teardown and the memory layout
// to the active homebrew loader. The title itself remains replaceable.
#include <stdio.h>
#include <string.h>
#include <switch.h>

static const char path[] = "sdmc:/switch/thps4-nx/THPS4.nro";

static int present(void) {
    unsigned char header[32];
    FILE* f = fopen(path, "rb");
    if (!f) return 0;
    size_t n = fread(header, 1, sizeof(header), f);
    fclose(f);
    return n == sizeof(header) && memcmp(header + 16, "NRO0", 4) == 0;
}

int main(int argc, char** argv) {
    (void)argc;
    (void)argv;
    const char* why;
    AppletType type = appletGetAppletType();
    if (type != AppletType_Application && type != AppletType_SystemApplication)
        why = "Use full application mode, not the Album applet.";
    else if (!envHasNextLoad())
        why = "This loader cannot chain applications. Run THPS4.nro directly.";
    else if (!present())
        why = "Missing or invalid THPS4.nro. Check the SD update directory.";
    else {
        if (R_SUCCEEDED(envSetNextLoad(path, path))) return 0;
        why = "Loader refused the target. Run THPS4.nro directly.";
    }
    consoleInit(NULL);
    padConfigureInput(1, HidNpadStyleSet_NpadStandard);
    PadState pad;
    padInitializeDefault(&pad);
    printf("\n  THPS4 NX\n\n  %s\n\n  %s\n\n  Press + or B to return.\n", why, path);
    while (appletMainLoop()) {
        padUpdate(&pad);
        if (padGetButtonsDown(&pad) & (HidNpadButton_Plus | HidNpadButton_B)) break;
        consoleUpdate(NULL);
    }
    consoleExit(NULL);
    return 1;
}
