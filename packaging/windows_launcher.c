#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <sddl.h>
#include <stdbool.h>
#include <wchar.h>

enum { PATH_CAPACITY = 32768 };

typedef struct {
    const wchar_t *name;
    unsigned short resource_id;
} BundleFile;

#include "payload.h"

static int show_error(void) {
    MessageBoxW(NULL, L"De importer kon niet starten. Controleer of Windows toegang heeft tot je tijdelijke map.",
                L"OpenQuatt CiC Insights", MB_OK | MB_ICONERROR);
    return 1;
}

static bool make_temp_dir(wchar_t *directory) {
    const wchar_t prefix[] = L"OpenQuatt-CiC-";
    const wchar_t hex[] = L"0123456789abcdef";
    unsigned char random[16];
    DWORD length = GetTempPathW(PATH_CAPACITY, directory);
    if (length == 0 || length + ARRAYSIZE(prefix) + 2 * ARRAYSIZE(random) > PATH_CAPACITY) {
        return false;
    }
    wmemcpy(directory + length, prefix, ARRAYSIZE(prefix) - 1);
    wchar_t *suffix = directory + length + ARRAYSIZE(prefix) - 1;

    // Keep the extracted executable files private even if TEMP points to a shared directory.
    PSECURITY_DESCRIPTOR permissions;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;OICI;FA;;;OW)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)", SDDL_REVISION_1, &permissions, NULL)) {
        return false;
    }
    SECURITY_ATTRIBUTES security = {sizeof(security), permissions, FALSE};
    bool created = false;
    for (int attempt = 0; attempt < 3; ++attempt) {
        if (BCryptGenRandom(NULL, random, sizeof(random), BCRYPT_USE_SYSTEM_PREFERRED_RNG) < 0) {
            break;
        }
        for (size_t i = 0; i < ARRAYSIZE(random); ++i) {
            suffix[2 * i] = hex[random[i] >> 4];
            suffix[2 * i + 1] = hex[random[i] & 15];
        }
        suffix[2 * ARRAYSIZE(random)] = L'\0';
        created = CreateDirectoryW(directory, &security);
        if (created || GetLastError() != ERROR_ALREADY_EXISTS) {
            break;
        }
    }

    LocalFree(permissions);
    return created;
}

static bool path_in_bundle(wchar_t *path, const wchar_t *directory, const wchar_t *name) {
    int length = swprintf(path, PATH_CAPACITY, L"%ls\\%ls", directory, name);
    return length >= 0 && length < PATH_CAPACITY;
}

static bool write_bundle_file(const wchar_t *path, unsigned short resource_id) {
    DWORD size = 0;
    const void *data = NULL;
    if (resource_id != 0) {
        HRSRC resource = FindResourceW(NULL, MAKEINTRESOURCEW(resource_id), MAKEINTRESOURCEW(10));
        if (!resource) {
            return false;
        }
        size = SizeofResource(NULL, resource);
        HGLOBAL loaded = LoadResource(NULL, resource);
        data = loaded ? LockResource(loaded) : NULL;
        if (!size || !data) {
            return false;
        }
    }
    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        return false;
    }
    DWORD written = 0;
    bool ok = size == 0 || (WriteFile(file, data, size, &written, NULL) && written == size);
    return CloseHandle(file) && ok;
}

static bool extract_bundle(const wchar_t *directory, wchar_t *path) {
    for (size_t i = 0; i < ARRAYSIZE(bundle_dirs); ++i) {
        if (!path_in_bundle(path, directory, bundle_dirs[i]) || !CreateDirectoryW(path, NULL)) {
            return false;
        }
    }
    for (size_t i = 0; i < ARRAYSIZE(bundle_files); ++i) {
        const BundleFile *file = &bundle_files[i];
        if (!path_in_bundle(path, directory, file->name) || !write_bundle_file(path, file->resource_id)) {
            return false;
        }
    }
    return true;
}

static void remove_bundle(const wchar_t *directory, wchar_t *path) {
    for (size_t i = 0; i < ARRAYSIZE(bundle_files); ++i) {
        if (path_in_bundle(path, directory, bundle_files[i].name)) {
            DeleteFileW(path);
        }
    }
    for (size_t i = ARRAYSIZE(bundle_dirs); i > 0; --i) {
        if (path_in_bundle(path, directory, bundle_dirs[i - 1])) {
            RemoveDirectoryW(path);
        }
    }
    RemoveDirectoryW(directory);
}

static bool run_importer(const wchar_t *directory, wchar_t *path, bool self_test) {
    if (!path_in_bundle(path, directory, L"runtime\\pythonw.exe")) {
        return false;
    }

    wchar_t command[80];
    swprintf(command, ARRAYSIZE(command), L"\"runtime\\pythonw.exe\" -B \"app\\desktop.py\"%ls",
             self_test ? L" --self-test" : L"");
    STARTUPINFOW startup = {0};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION child = {0};
    if (!CreateProcessW(path, command, NULL, NULL, FALSE, 0, NULL, directory, &startup, &child)) {
        return false;
    }

    CloseHandle(child.hThread);
    DWORD exit_code = 1;
    if (WaitForSingleObject(child.hProcess, INFINITE) == WAIT_OBJECT_0) {
        GetExitCodeProcess(child.hProcess, &exit_code);
    }
    CloseHandle(child.hProcess);
    return exit_code == 0;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show) {
    (void)instance;
    (void)previous;
    (void)show;

    wchar_t directory[PATH_CAPACITY];
    wchar_t path[PATH_CAPACITY];
    bool self_test = wcscmp(arguments, L"--self-test") == 0;
    if (!make_temp_dir(directory)) {
        return self_test ? 1 : show_error();
    }
    bool ok = extract_bundle(directory, path) && run_importer(directory, path, self_test);
    remove_bundle(directory, path);
    return ok ? 0 : (self_test ? 1 : show_error());
}
