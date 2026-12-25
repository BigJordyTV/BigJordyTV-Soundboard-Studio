#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "echo_engine.hpp"

// Classic Winamp DSP ABI, version 0x20. Only 16-bit interleaved PCM is processed.
struct DSPModule {
    char *description;
    HWND hwndParent;
    HINSTANCE hDllInstance;
    void (__cdecl *Config)(DSPModule*);
    int (__cdecl *Init)(DSPModule*);
    int (__cdecl *ModifySamples)(DSPModule*, short*, int, int, int, int);
    void (__cdecl *Quit)(DSPModule*);
    void *userData;
};
struct DSPHeader {int version;char *description;DSPModule* (__cdecl *getModule)(int);};
struct Shared {
    volatile LONG settings; // 1 atomic word
    volatile LONG pid;
    volatile LONG state; // 0 inactive; 1 ready; 2 16-bit PCM; 3 unsupported; 4 processing error
};
static_assert(sizeof(Shared)==12,"IPC ABI must match Python");
static HANDLE mapping=nullptr;
static Shared *shared=nullptr;
static EchoEngine echo;
static LONG read_word(volatile LONG *value) {return InterlockedCompareExchange(value,0,0);}
static void set_word(volatile LONG *ptr,LONG val) {InterlockedExchange(ptr,val);}
static void __cdecl config(DSPModule *self) {
    MessageBoxW(self->hwndParent,L"Open BigJordyTV Soundboard Studio to control live echo, delay and feedback. The echo is disabled by default. This plug-in processes 16-bit PCM.",L"BigJordyTV Live Echo",MB_OK|MB_ICONINFORMATION);
}
static int __cdecl init(DSPModule*) {
    mapping=CreateFileMappingW(INVALID_HANDLE_VALUE,nullptr,PAGE_READWRITE,0,DWORD(sizeof(Shared)),L"Local\\BigJordyTVStudioEcho_v1");
    if(!mapping)return 1;
    shared=static_cast<Shared*>(MapViewOfFile(mapping,FILE_MAP_ALL_ACCESS,0,0,sizeof(Shared)));
    if(!shared){CloseHandle(mapping);mapping=nullptr;return 1;}
    // Reject a second active Winamp instance rather than sharing effects unintentionally.
    const LONG pid=LONG(GetCurrentProcessId());
    const LONG existing=read_word(&shared->pid);
    if(existing!=0 && existing!=pid) {
        HANDLE prior=OpenProcess(SYNCHRONIZE,FALSE,DWORD(existing));
        const DWORD error=GetLastError();
        if((prior && WaitForSingleObject(prior,0)!=WAIT_OBJECT_0)||(!prior&&error==ERROR_ACCESS_DENIED)){
            if(prior)CloseHandle(prior);
            UnmapViewOfFile(shared);CloseHandle(mapping);shared=nullptr;mapping=nullptr;return 1;
        }
        if(prior)CloseHandle(prior);
    }
    set_word(&shared->pid,pid);
    set_word(&shared->state,1);
    echo.reset();
    return 0;
}
static int __cdecl modify(DSPModule*,short *samples,int frames,int bps,int channels,int rate) {
    if(!shared)return frames;
    try {
        const auto settings=EchoSettings::unpack(uint32_t(read_word(&shared->settings)));
        const bool ok=echo.process(reinterpret_cast<int16_t*>(samples),frames,bps,channels,rate,settings);
        set_word(&shared->state,ok?2:3);
    } catch(...) {echo.reset();set_word(&shared->state,4);}
    return frames;
}
static void __cdecl quit(DSPModule*) {
    echo.reset();
    if(shared) {
        set_word(&shared->state,0);set_word(&shared->pid,0);
        UnmapViewOfFile(shared);shared=nullptr;
    }
    if(mapping){CloseHandle(mapping);mapping=nullptr;}
}
static char module_name[]="BigJordyTV Live Echo";
static char header_name[]="BigJordyTV Soundboard Studio Echo 1.1";
static DSPModule module={module_name,nullptr,nullptr,config,init,modify,quit,nullptr};
static DSPModule* __cdecl get_module(int index) {return index==0?&module:nullptr;}
static DSPHeader header={0x20,header_name,get_module};
extern "C" DSPHeader* __cdecl winampDSPGetHeader2() {return &header;}
