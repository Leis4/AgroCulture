// Portable Windows entry point. The offline page is embedded during packaging.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <shlwapi.h>
#include "embedded.h"

static wchar_t folder[MAX_PATH];
static wchar_t page[MAX_PATH];
static wchar_t fileUrl[2084];
static wchar_t edgeArguments[2084 + 12];

static void fail(const wchar_t* message) {
    MessageBoxW(nullptr, message, L"Fiduce Agro", MB_ICONERROR);
    ExitProcess(1);
}

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    const wchar_t suffix[] = L"\\FiduceAgroDemo";
    const wchar_t filename[] = L"\\FiduceAgro.html";
    const DWORD capacity = MAX_PATH - ARRAYSIZE(suffix) - ARRAYSIZE(filename);
    const DWORD used = GetEnvironmentVariableW(L"LOCALAPPDATA", folder, capacity);
    if (!used || used >= capacity) {
        fail(L"Could not locate the local application folder.");
    }
    lstrcatW(folder, suffix);
    if (!CreateDirectoryW(folder, nullptr) && GetLastError() != ERROR_ALREADY_EXISTS) {
        fail(L"Could not create the Fiduce Agro folder.");
    }
    lstrcpyW(page, folder);
    lstrcatW(page, filename);

    HANDLE file = CreateFileW(page, GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                              CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        fail(L"Could not create the offline page.");
    }
    DWORD written = 0;
    const BOOL saved = WriteFile(file, app_data, sizeof app_data, &written, nullptr);
    CloseHandle(file);
    if (!saved || written != sizeof app_data) {
        fail(L"Could not save the offline page.");
    }

    DWORD urlLength = ARRAYSIZE(fileUrl);
    HINSTANCE result = nullptr;
    if (SUCCEEDED(UrlCreateFromPathW(page, fileUrl, &urlLength, 0))) {
        lstrcpyW(edgeArguments, L"--app=\"");
        lstrcatW(edgeArguments, fileUrl);
        lstrcatW(edgeArguments, L"\"");
        result = ShellExecuteW(nullptr, L"open", L"msedge.exe",
                               edgeArguments, nullptr, SW_SHOWNORMAL);
    }
    if (reinterpret_cast<INT_PTR>(result) <= 32) {
        result = ShellExecuteW(nullptr, L"open", page, nullptr, nullptr, SW_SHOWNORMAL);
    }
    if (reinterpret_cast<INT_PTR>(result) <= 32) {
        fail(L"Could not open the offline page in a browser.");
    }
    return 0;
}
