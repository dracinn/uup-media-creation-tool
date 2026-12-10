/*
 * winisohelper: the few things the WinPE helper VM needs that cmd/reg/dism can't do.
 *
 *   winisohelper progress <message>
 *       Publish a status line on the host's progress disk (see progress() below).
 *   winisohelper psf-delta <psf> <list.tsv> <dest-root>
 *       Expand PA30/PA31 entries of a PSF express container (the RAW entries are expanded on
 *       macOS). list.tsv lines: offset \t length \t filetime \t relative\path (UTF-8).
 *   winisohelper reg-set-dword <HKLM\key\path> <name> <value>
 *   winisohelper reg-delete-value <HKLM\key\path> <name>
 *       Registry writes that bypass the key ACL (TrustedInstaller-owned keys in a loaded offline
 *       hive) using REG_OPTION_BACKUP_RESTORE with SeBackup/SeRestore privileges.
 */
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

typedef struct {
    union { LPCVOID lpcStart; LPVOID lpStart; };
    SIZE_T uSize;
    BOOL Editable;
} DELTA_INPUT;

typedef struct {
    LPVOID lpStart;
    SIZE_T uSize;
} DELTA_OUTPUT;

typedef BOOL (WINAPI *ApplyDeltaB_t)(ULONGLONG, DELTA_INPUT, DELTA_INPUT, DELTA_OUTPUT *);
typedef BOOL (WINAPI *DeltaFree_t)(LPVOID);

static void fail(const char *what) {
    fprintf(stderr, "winisohelper: %s failed (error %lu)\n", what, GetLastError());
    exit(1);
}

static wchar_t *utf8_to_wide(const char *s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s, -1, NULL, 0);
    wchar_t *w = malloc(sizeof(wchar_t) * n);
    MultiByteToWideChar(CP_UTF8, 0, s, -1, w, n);
    return w;
}

/* \\?\ prefixed absolute path so component-store names past MAX_PATH still work. */
static wchar_t *long_path(const wchar_t *root, const wchar_t *rel) {
    size_t n = wcslen(root) + wcslen(rel) + 8;
    wchar_t *p = malloc(sizeof(wchar_t) * n);
    swprintf(p, n, L"\\\\?\\%ls\\%ls", root, rel);
    for (wchar_t *c = p + 4; *c; c++)
        if (*c == L'/') *c = L'\\';
    return p;
}

static void make_parent_dirs(wchar_t *path) {
    for (wchar_t *c = path + 7; *c; c++) {
        if (*c == L'\\') {
            *c = 0;
            CreateDirectoryW(path, NULL);
            *c = L'\\';
        }
    }
}

static int psf_delta(const char *psf_path, const char *list_path, const char *dest_root) {
    HMODULE dll = LoadLibraryW(L"UpdateCompression.dll");
    if (!dll) dll = LoadLibraryW(L"msdelta.dll");
    if (!dll) fail("LoadLibrary(UpdateCompression.dll/msdelta.dll)");
    ApplyDeltaB_t ApplyDeltaB = (ApplyDeltaB_t)GetProcAddress(dll, "ApplyDeltaB");
    DeltaFree_t DeltaFree = (DeltaFree_t)GetProcAddress(dll, "DeltaFree");
    if (!ApplyDeltaB || !DeltaFree) fail("GetProcAddress(ApplyDeltaB)");

    wchar_t *wpsf = utf8_to_wide(psf_path);
    HANDLE psf = CreateFileW(wpsf, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    if (psf == INVALID_HANDLE_VALUE) fail("open psf");
    FILE *list = fopen(list_path, "rb");
    if (!list) fail("open list");
    wchar_t *root = utf8_to_wide(dest_root);

    char line[4096];
    int count = 0;
    while (fgets(line, sizeof line, list)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!*line) continue;
        char *save = NULL;
        char *s_off = strtok_s(line, "\t", &save);
        char *s_len = strtok_s(NULL, "\t", &save);
        char *s_time = strtok_s(NULL, "\t", &save);
        char *s_name = strtok_s(NULL, "\t", &save);
        if (!s_name) { fprintf(stderr, "bad list line\n"); return 1; }
        ULONGLONG off = _strtoui64(s_off, NULL, 10);
        SIZE_T len = (SIZE_T)_strtoui64(s_len, NULL, 10);
        ULONGLONG ft = _strtoui64(s_time, NULL, 10);

        BYTE *buf = malloc(len);
        LARGE_INTEGER li = {.QuadPart = (LONGLONG)off};
        DWORD got = 0;
        if (!SetFilePointerEx(psf, li, NULL, FILE_BEGIN) || !ReadFile(psf, buf, (DWORD)len, &got, NULL) || got != len)
            fail("read psf");

        DELTA_INPUT src = {.lpcStart = NULL, .uSize = 0, .Editable = FALSE};
        DELTA_INPUT delta = {.lpcStart = buf, .uSize = len, .Editable = FALSE};
        DELTA_OUTPUT out = {0};
        if (!ApplyDeltaB(0, src, delta, &out)) {
            fprintf(stderr, "ApplyDeltaB failed for %s (error %lu)\n", s_name, GetLastError());
            return 1;
        }

        wchar_t *wname = utf8_to_wide(s_name);
        wchar_t *target = long_path(root, wname);
        make_parent_dirs(target);
        HANDLE h = CreateFileW(target, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h == INVALID_HANDLE_VALUE) fail("create output");
        DWORD wrote = 0;
        if (!WriteFile(h, out.lpStart, (DWORD)out.uSize, &wrote, NULL) || wrote != out.uSize) fail("write output");
        FILETIME t = {.dwLowDateTime = (DWORD)ft, .dwHighDateTime = (DWORD)(ft >> 32)};
        SetFileTime(h, &t, &t, &t);
        CloseHandle(h);

        DeltaFree(out.lpStart);
        free(buf);
        free(wname);
        free(target);
        count++;
    }
    CloseHandle(psf);
    printf("psf-delta: expanded %d files\n", count);
    return 0;
}

static void enable_privilege(const wchar_t *name) {
    HANDLE tok;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, &tok)) fail("OpenProcessToken");
    TOKEN_PRIVILEGES tp = {.PrivilegeCount = 1};
    if (!LookupPrivilegeValueW(NULL, name, &tp.Privileges[0].Luid)) fail("LookupPrivilegeValue");
    tp.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED;
    AdjustTokenPrivileges(tok, FALSE, &tp, sizeof tp, NULL, NULL);
    if (GetLastError() != ERROR_SUCCESS) fail("AdjustTokenPrivileges");
    CloseHandle(tok);
}

static HKEY open_backup_key(const char *path) {
    enable_privilege(L"SeBackupPrivilege");
    enable_privilege(L"SeRestorePrivilege");
    const char *sub = path;
    if (_strnicmp(sub, "HKLM\\", 5) == 0) sub += 5;
    else if (_strnicmp(sub, "HKEY_LOCAL_MACHINE\\", 19) == 0) sub += 19;
    else { fprintf(stderr, "only HKLM paths are supported\n"); exit(1); }
    wchar_t *wsub = utf8_to_wide(sub);
    HKEY key;
    LSTATUS st = RegCreateKeyExW(HKEY_LOCAL_MACHINE, wsub, 0, NULL, REG_OPTION_BACKUP_RESTORE,
                                 KEY_ALL_ACCESS, NULL, &key, NULL);
    if (st != ERROR_SUCCESS) { SetLastError(st); fail("RegCreateKeyEx"); }
    free(wsub);
    return key;
}

static int reg_set_dword(const char *path, const char *name, const char *value) {
    HKEY key = open_backup_key(path);
    DWORD v = (DWORD)strtoul(value, NULL, 0);
    wchar_t *wname = utf8_to_wide(name);
    LSTATUS st = RegSetValueExW(key, wname, 0, REG_DWORD, (const BYTE *)&v, sizeof v);
    if (st != ERROR_SUCCESS) { SetLastError(st); fail("RegSetValueEx"); }
    RegCloseKey(key);
    printf("reg-set-dword: %s\\%s = %lu\n", path, name, v);
    return 0;
}

static int reg_delete_value(const char *path, const char *name) {
    HKEY key = open_backup_key(path);
    wchar_t *wname = utf8_to_wide(name);
    LSTATUS st = RegDeleteValueW(key, wname);
    RegCloseKey(key);
    if (st != ERROR_SUCCESS && st != ERROR_FILE_NOT_FOUND) { SetLastError(st); fail("RegDeleteValue"); }
    printf("reg-delete-value: %s\\%s (%s)\n", path, name, st == ERROR_SUCCESS ? "deleted" : "absent");
    return 0;
}

/*
 * Progress channel: the host attaches a tiny raw disk whose first sector starts with MAGIC.
 * We find it among \\.\PhysicalDriveN and overwrite sector 0 with MAGIC, a sequence number and
 * the message; the host polls the image file to show live progress.
 */
#define PROGRESS_MAGIC "WINISO-PROGRESS1"
#define PROGRESS_SIZE 4096

static int progress(const char *message) {
    static const char seq_file[] = "X:\\winiso-progress.seq";
    unsigned long seq = 0;
    FILE *sf = fopen(seq_file, "r");
    if (sf) { fscanf(sf, "%lu", &seq); fclose(sf); }
    seq++;
    sf = fopen(seq_file, "w");
    if (sf) { fprintf(sf, "%lu", seq); fclose(sf); }

    BYTE *buf = VirtualAlloc(NULL, PROGRESS_SIZE, MEM_COMMIT, PAGE_READWRITE);
    for (int n = 0; n < 16; n++) {
        wchar_t dev[32];
        swprintf(dev, 32, L"\\\\.\\PhysicalDrive%d", n);
        HANDLE h = CreateFileW(dev, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                               OPEN_EXISTING, FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH, NULL);
        if (h == INVALID_HANDLE_VALUE) continue;
        DWORD got = 0;
        if (ReadFile(h, buf, PROGRESS_SIZE, &got, NULL) && got == PROGRESS_SIZE &&
            memcmp(buf, PROGRESS_MAGIC, strlen(PROGRESS_MAGIC)) == 0) {
            memset(buf, 0, PROGRESS_SIZE);
            _snprintf((char *)buf, PROGRESS_SIZE - 1, "%s\n%lu\n%s\n", PROGRESS_MAGIC, seq, message);
            LARGE_INTEGER zero = {0};
            DWORD wrote = 0;
            SetFilePointerEx(h, zero, NULL, FILE_BEGIN);
            WriteFile(h, buf, PROGRESS_SIZE, &wrote, NULL);
            FlushFileBuffers(h);
            CloseHandle(h);
            break;
        }
        CloseHandle(h);
    }
    VirtualFree(buf, 0, MEM_RELEASE);
    printf("[progress %lu] %s\n", seq, message);
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "progress") == 0) return progress(argv[2]);
    if (argc == 5 && strcmp(argv[1], "psf-delta") == 0) return psf_delta(argv[2], argv[3], argv[4]);
    if (argc == 5 && strcmp(argv[1], "reg-set-dword") == 0) return reg_set_dword(argv[2], argv[3], argv[4]);
    if (argc == 4 && strcmp(argv[1], "reg-delete-value") == 0) return reg_delete_value(argv[2], argv[3]);
    fprintf(stderr,
            "usage: winisohelper progress <message>\n"
            "       winisohelper psf-delta <psf> <list.tsv> <dest-root>\n"
            "       winisohelper reg-set-dword <HKLM\\path> <name> <value>\n"
            "       winisohelper reg-delete-value <HKLM\\path> <name>\n");
    return 2;
}
