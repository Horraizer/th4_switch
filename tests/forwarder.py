"""Run the actual forwarder with local, silent loader service doubles."""
from pathlib import Path
import os
import subprocess
import tempfile

os.chdir(Path(__file__).resolve().parents[1])
probe = r"""
#include <assert.h>
#include <stdio.h>
#include <string.h>
typedef int AppletType;
typedef int PadState;
enum { AppletType_Application, AppletType_SystemApplication, Album,
       HidNpadStyleSet_NpadStandard, HidNpadButton_Plus, HidNpadButton_B };
static int mode, supports, target, calls, accepted, consoles;
static const char expected[] = "sdmc:/switch/thps4-nx/THPS4.nro";
static int appletGetAppletType(void) { return mode; }
static int envHasNextLoad(void) { return supports; }
static int envSetNextLoad(const char* file, const char* args) {
    assert(!strcmp(file,expected) && !strcmp(args,expected));
    ++calls;
    return accepted ? 0 : 1;
}
static FILE* local(const char* file, const char* flags) {
    assert(!strcmp(file,expected) && !strcmp(flags,"rb"));
    return target ? fopen(target==1?"bad.bin":"good.bin","rb") : NULL;
}
#define R_SUCCEEDED(r) ((r)==0)
#define consoleInit(x) (++consoles)
#define padConfigureInput(a,b) ((void)0)
#define padInitializeDefault(a) ((void)0)
#define appletMainLoop() 0
#define padUpdate(a) ((void)0)
#define padGetButtonsDown(a) 0
#define consoleUpdate(a) ((void)0)
#define consoleExit(a) ((void)0)
#define printf(...) ((void)0)
#define fopen local
#define main forward
#include "tools/forwarder.c"
#undef main
int main(void) {
    for (mode=0;mode<3;mode++) for (supports=0;supports<=1;supports++)
        for (target=0;target<=2;target++) for (accepted=0;accepted<=1;accepted++) {
            calls=consoles=0;
            int ok = mode!=Album && supports && target==2;
            assert(forward(0,NULL)==!(ok && accepted));
            assert(calls==ok && consoles==!(ok && accepted));
        }
    return 0;
}
"""
with tempfile.TemporaryDirectory(dir="build") as d:
    folder = Path(d).resolve()
    (folder / "switch.h").write_bytes(b"\n")
    (folder / "good.bin").write_bytes(bytes(16) + b"NRO0" + bytes(12))
    (folder / "bad.bin").write_bytes(bytes(32))
    exe = folder / "forward.exe"
    subprocess.run(["gcc", "-std=c11", "-O2", "-I" + str(folder), "-x", "c", "-", "-o", str(exe)],
                   input=probe.encode("ascii"), check=True)
    subprocess.run([exe], cwd=folder, timeout=10, check=True)
print("PASS hbmenu target, application mode, invalid path and loader failures")
