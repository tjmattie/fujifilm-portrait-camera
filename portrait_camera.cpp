// x64 DirectShow source and the local, single-writer portrait output.
#include <chrono>
#include <new>
#include <streams.h>
#include <ks.h>
#include <ksmedia.h>

extern "C" BOOL WINAPI DllEntryPoint(HINSTANCE, ULONG, LPVOID);
BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID reserved) {
    return DllEntryPoint(module, reason, reserved);
}

static const CLSID cameraId = {0x4f19ec78,0xb3a1,0x47a5,{0x9f,0x68,0x95,0xd0,0x51,0x24,0x87,0xf3}};
static const GUID i420 = {MAKEFOURCC('I','4','2','0'),0,0x10,{0x80,0,0,0xaa,0,0x38,0x9b,0x71}};
constexpr int width = 1920, height = 1080, pixels = width * height, bytes = pixels * 3 / 2;
constexpr REFERENCE_TIME interval = 10000000 / 30;
constexpr auto mappingName = L"Local\\FujifilmPortrait.4f19ec78.I420.1080";
constexpr auto readerName = L"Local\\FujifilmPortrait.4f19ec78.Reader";

// Each running capture pin holds one handle. The last stop (or process exit)
// removes the marker automatically, even if several clients share the feed.
extern "C" __declspec(dllexport) BOOL WINAPI PortraitRequested() {
    HANDLE active = OpenEventW(SYNCHRONIZE, FALSE, readerName);
    if (!active) return FALSE;
    CloseHandle(active);
    return TRUE;
}

// Finish the inactive buffer before publishing its sequence. Readers never
// stall the preview or each other, even when an app suspends its capture thread.
struct Video {
    volatile LONG sequence;
    volatile ULONGLONG written[2];
    BYTE frame[2][bytes];
};
static HANDLE publisher, publishedFile;
static Video *output;

extern "C" __declspec(dllexport) DWORD WINAPI PortraitStart() {
    HANDLE owner = CreateEventW(nullptr, TRUE, FALSE, L"Local\\FujifilmPortrait.4f19ec78.Sender");
    DWORD error = GetLastError();
    if (!owner) return error;
    if (error == ERROR_ALREADY_EXISTS) {
        CloseHandle(owner);
        return error;
    }
    HANDLE file = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0,
                                     sizeof(Video), mappingName);
    if (file) {
        output = static_cast<Video *>(MapViewOfFile(file, FILE_MAP_WRITE, 0, 0, sizeof(Video)));
        error = GetLastError();
        if (!output) CloseHandle(file);
    } else error = GetLastError();
    if (!output) {
        CloseHandle(owner);
        return error;
    }
    publisher = owner;
    publishedFile = file;
    output->written[0] = output->written[1] = 0;
    return ERROR_SUCCESS;
}

extern "C" __declspec(dllexport) void WINAPI PortraitSend(const BYTE *frame) {
    unsigned index = (output->sequence & 1) ^ 1;
    output->written[index] = 0;
    memcpy(output->frame[index], frame, bytes);
    output->written[index] = GetTickCount64();
    InterlockedIncrement(&output->sequence);
}

extern "C" __declspec(dllexport) void WINAPI PortraitStop() {
    output->written[0] = output->written[1] = 0;
    InterlockedIncrement(&output->sequence);
    ZeroMemory(output->frame, sizeof(output->frame));
    UnmapViewOfFile(output);
    output = nullptr;
    CloseHandle(publishedFile);
    CloseHandle(publisher);
}

class CapturePin final : public CSourceStream, public IAMStreamConfig, public IKsPropertySet {
    const Video *video = nullptr;
    HANDLE subscription = nullptr;
    HANDLE reader = nullptr;
    HANDLE timer = nullptr;
    using Clock = std::chrono::steady_clock;
    Clock::time_point start;
    REFERENCE_TIME next = 0;
    LONG previous = 0;
public:
    CapturePin(HRESULT *hr, CSource *filter)
        : CSourceStream(L"Portrait video", hr, filter, L"Capture") {}
    DECLARE_IUNKNOWN;
    STDMETHODIMP NonDelegatingQueryInterface(REFIID id, void **out) override {
        if (id == IID_IAMStreamConfig) return GetInterface(static_cast<IAMStreamConfig *>(this), out);
        if (id == IID_IKsPropertySet) return GetInterface(static_cast<IKsPropertySet *>(this), out);
        return CSourceStream::NonDelegatingQueryInterface(id, out);
    }

    HRESULT GetMediaType(CMediaType *type) override {
        VIDEOINFOHEADER info{};
        info.AvgTimePerFrame = interval;
        info.dwBitRate = bytes * 8 * 30;
        info.bmiHeader = {sizeof(BITMAPINFOHEADER), width, height, 1, 12, i420.Data1, bytes};
        type->SetType(&MEDIATYPE_Video);
        type->SetSubtype(&i420);
        type->SetFormatType(&FORMAT_VideoInfo);
        type->SetSampleSize(bytes);
        return type->SetFormat(reinterpret_cast<BYTE *>(&info), sizeof(info)) ? S_OK : E_OUTOFMEMORY;
    }
    HRESULT CheckMediaType(const CMediaType *type) override {
        return SetFormat(const_cast<CMediaType *>(type));
    }
    STDMETHODIMP SetFormat(AM_MEDIA_TYPE *type) override {
        if (!type) return S_OK;  // Reset to the sole advertised format.
        if (type->majortype != MEDIATYPE_Video || type->subtype != i420 ||
            type->formattype != FORMAT_VideoInfo || !type->pbFormat ||
            type->cbFormat < sizeof(VIDEOINFOHEADER)) return VFW_E_INVALIDMEDIATYPE;
        const auto &bmi = reinterpret_cast<VIDEOINFOHEADER *>(type->pbFormat)->bmiHeader;
        return bmi.biWidth == width && bmi.biHeight == height && bmi.biCompression == i420.Data1
            ? S_OK : VFW_E_INVALIDMEDIATYPE;
    }
    STDMETHODIMP GetFormat(AM_MEDIA_TYPE **out) override {
        if (!out) return E_POINTER;
        CMediaType type;
        HRESULT hr = GetMediaType(&type);
        if (FAILED(hr)) return hr;
        *out = CreateMediaType(&type);
        return *out ? S_OK : E_OUTOFMEMORY;
    }
    STDMETHODIMP GetNumberOfCapabilities(int *count, int *size) override {
        if (!count || !size) return E_POINTER;
        *count = 1;
        *size = sizeof(VIDEO_STREAM_CONFIG_CAPS);
        return S_OK;
    }
    STDMETHODIMP GetStreamCaps(int i, AM_MEDIA_TYPE **out, BYTE *data) override {
        if (i != 0) return S_FALSE;
        if (!data) return E_POINTER;
        auto &caps = *reinterpret_cast<VIDEO_STREAM_CONFIG_CAPS *>(data);
        caps = {};
        caps.guid = FORMAT_VideoInfo;
        caps.InputSize = caps.MinCroppingSize = caps.MaxCroppingSize =
            caps.MinOutputSize = caps.MaxOutputSize = {width, height};
        caps.CropGranularityX = caps.CropGranularityY = caps.OutputGranularityX = caps.OutputGranularityY = 1;
        caps.MinFrameInterval = caps.MaxFrameInterval = interval;
        caps.MinBitsPerSecond = caps.MaxBitsPerSecond = bytes * 8 * 30;
        return GetFormat(out);
    }
    STDMETHODIMP Set(REFGUID, DWORD, LPVOID, DWORD, LPVOID, DWORD) override { return E_NOTIMPL; }
    STDMETHODIMP QuerySupported(REFGUID set, DWORD id, DWORD *flags) override {
        if (set != AMPROPSETID_Pin) return E_PROP_SET_UNSUPPORTED;
        if (id != AMPROPERTY_PIN_CATEGORY) return E_PROP_ID_UNSUPPORTED;
        if (flags) *flags = KSPROPERTY_SUPPORT_GET;
        return S_OK;
    }
    STDMETHODIMP Get(REFGUID set, DWORD id, LPVOID, DWORD, LPVOID data, DWORD size, DWORD *used) override {
        HRESULT hr = QuerySupported(set, id, nullptr);
        if (FAILED(hr)) return hr;
        if (used) *used = sizeof(GUID);
        if (!data) return used ? S_OK : E_POINTER;
        if (size < sizeof(GUID)) return E_INVALIDARG;
        memcpy(data, &PIN_CATEGORY_CAPTURE, sizeof(GUID));
        return S_OK;
    }
    HRESULT DecideBufferSize(IMemAllocator *allocator, ALLOCATOR_PROPERTIES *props) override {
        if (props->cBuffers < 2) props->cBuffers = 2;
        props->cbBuffer = bytes;
        ALLOCATOR_PROPERTIES actual{};
        HRESULT hr = allocator->SetProperties(props, &actual);
        if (FAILED(hr)) return hr;
        return actual.cbBuffer >= bytes ? S_OK : E_FAIL;
    }
    HRESULT OnThreadCreate() override {
        timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
                                       TIMER_MODIFY_STATE | SYNCHRONIZE);
        if (!timer) return HRESULT_FROM_WIN32(GetLastError());
        start = Clock::now();
        next = 0;
        previous = 0;
        return S_OK;
    }
    HRESULT OnThreadDestroy() override {
        if (reader) CloseHandle(reader);
        reader = nullptr;
        if (video) UnmapViewOfFile(video);
        if (subscription) CloseHandle(subscription);
        subscription = nullptr;
        video = nullptr;
        CloseHandle(timer);
        return S_OK;
    }
    HRESULT FillBuffer(IMediaSample *sample) override {
        if (!reader) {
            reader = CreateEventW(nullptr, TRUE, TRUE, readerName);
            if (!reader) return HRESULT_FROM_WIN32(GetLastError());
        }
        BYTE *dest = nullptr;
        if (sample->GetSize() < bytes || FAILED(sample->GetPointer(&dest))) return E_FAIL;
        using Tick = std::chrono::duration<REFERENCE_TIME, std::ratio<1, 10000000>>;
        REFERENCE_TIME now = std::chrono::duration_cast<Tick>(Clock::now() - start).count();
        if (now - next > interval) next = now;
        // A late USB frame may arrive one period behind the graph clock.
        REFERENCE_TIME wake = next;
        for (;;) {
            if (now < wake) {
                LARGE_INTEGER due{};
                due.QuadPart = now - wake;
                if (!SetWaitableTimer(timer, &due, 0, nullptr, nullptr, FALSE)) return E_FAIL;
                if (WaitForSingleObject(timer, 250) != WAIT_OBJECT_0) return E_FAIL;
            }
            if (!video || previous != video->sequence ||
                GetTickCount64() - video->written[previous & 1] >= 500) break;
            now = std::chrono::duration_cast<Tick>(Clock::now() - start).count();
            if (now >= next + interval) break;
            wake = now + 20000;
        }

        if (!video) {
            HANDLE file = OpenFileMappingW(FILE_MAP_READ, FALSE, mappingName);
            if (file) {
                video = static_cast<const Video *>(MapViewOfFile(file, FILE_MAP_READ, 0, 0, sizeof(Video)));
                if (video) subscription = file;
                else CloseHandle(file);
            }
        }
        bool live = false;
        if (video) {
            // USB often delivers two frames together. Read the older one
            // first while it is still intact, otherwise catch up immediately.
            LONG newest = video->sequence;
            int backlog = next && ULONG(newest) - ULONG(previous) == 2 ? 1 : 0;
            for (; backlog >= 0 && !live; --backlog) {
                LONG seq = LONG(ULONG(newest) - backlog);
                previous = seq;
                ULONGLONG when = video->written[seq & 1];
                if (!when || GetTickCount64() - when >= 500) continue;
                memcpy(dest, video->frame[seq & 1], bytes);
                MemoryBarrier();
                live = video->written[seq & 1] == when &&
                    ULONG(video->sequence) - ULONG(seq) < 2;
            }
        }
        if (!live) {
            memset(dest, 16, pixels);
            memset(dest + pixels, 128, bytes - pixels);
        }
        REFERENCE_TIME from = next;
        next += interval;
        sample->SetTime(&from, &next);
        sample->SetSyncPoint(TRUE);
        return sample->SetActualDataLength(bytes);
    }
};

static CUnknown *CALLBACK createCamera(IUnknown *outer, HRESULT *hr) {
    auto filter = new (std::nothrow) CSource(L"Fujifilm Portrait Camera", outer, cameraId, hr);
    if (!filter || !new (std::nothrow) CapturePin(hr, filter)) *hr = E_OUTOFMEMORY;
    return filter;
}
CFactoryTemplate g_Templates[] = {{L"Fujifilm Portrait Camera", &cameraId, createCamera, nullptr, nullptr}};
int g_cTemplates = 1;
