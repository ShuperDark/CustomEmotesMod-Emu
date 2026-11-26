#include "core.h"

#include <algorithm>
#include <cstdlib>

namespace ce {
namespace {

Image g_img;

struct SegCmd {
    uint32_t cmd, cmdsize;
    char segname[16];
    uint64_t vmaddr, vmsize, fileoff, filesize;
    uint32_t maxprot, initprot, nsects, flags;
};
struct Sect {
    char sectname[16], segname[16];
    uint64_t addr, size;
    uint32_t offset, align, reloff, nreloc, flags, r1, r2, r3;
};

bool name_is(const char* a, const char* b) { return strncmp(a, b, 16) == 0; }

}  // namespace

const Image& game() { return g_img; }

bool init_image() {
    uintptr_t base = (uintptr_t)emu_game_base();
    const uint32_t* h = (const uint32_t*)base;
    if (!h || h[0] != 0xfeedfacf) return false;
    g_img.base = base;
    uint32_t ncmds = h[4];
    const uint8_t* p = (const uint8_t*)base + 32;
    uint64_t text_vm = 0;
    uintptr_t lo = ~(uintptr_t)0, hi = 0;
    for (uint32_t i = 0; i < ncmds; i++) {
        const SegCmd* c = (const SegCmd*)p;
        if (c->cmd == 0x19) {
            if (name_is(c->segname, "__TEXT")) text_vm = c->vmaddr;
            const Sect* s = (const Sect*)(c + 1);
            for (uint32_t k = 0; k < c->nsects; k++, s++) {
                Range r{(uintptr_t)s->addr, (uintptr_t)(s->addr + s->size)};
                if (name_is(s->segname, "__TEXT") && name_is(s->sectname, "__text")) g_img.text = r;
                if (name_is(s->segname, "__TEXT") && name_is(s->sectname, "__cstring")) g_img.cstrings = r;
                if (name_is(s->segname, "__TEXT") && name_is(s->sectname, "__const")) g_img.tconst = r;
                if (name_is(s->segname, "__DATA_CONST") && name_is(s->sectname, "__const")) g_img.dconst = r;
                if (name_is(s->segname, "__DATA") && name_is(s->sectname, "__const")) g_img.dataconst2 = r;
            }
            if (!name_is(c->segname, "__PAGEZERO") && c->vmsize) {
                lo = std::min<uintptr_t>(lo, c->vmaddr);
                hi = std::max<uintptr_t>(hi, c->vmaddr + c->vmsize);
            }
        }
        p += c->cmdsize;
    }
    intptr_t slide = (intptr_t)base - (intptr_t)text_vm;
    for (Range* r : {&g_img.text, &g_img.cstrings, &g_img.tconst, &g_img.dconst, &g_img.dataconst2})
        if (r->hi) r->lo += slide, r->hi += slide;
    g_img.image = {lo + slide, hi + slide};
    CE_LOG("game image %llx..%llx text %llx..%llx const %llx..%llx", (unsigned long long)g_img.image.lo, (unsigned long long)g_img.image.hi,
           (unsigned long long)g_img.text.lo, (unsigned long long)g_img.text.hi, (unsigned long long)g_img.dconst.lo,
           (unsigned long long)g_img.dconst.hi);
    return g_img.text.hi != 0;
}

bool is_code(uintptr_t a) { return g_img.text.contains(a, 4); }

static uintptr_t find_string(const Range& r, const char* s, size_t n, bool whole = true) {
    if (!r.hi) return 0;
    const char* p = (const char*)r.lo;
    const char* end = (const char*)r.hi;
    while (p + n < end) {
        const char* q = (const char*)memchr(p, s[0], end - p - n);
        if (!q) return 0;
        if (memcmp(q, s, n + 1) == 0 && (!whole || q == (const char*)r.lo || q[-1] == 0)) return (uintptr_t)q;
        p = q + 1;
    }
    return 0;
}

static uintptr_t scan_qword(const Range& r, uint64_t v, uint64_t v2, uintptr_t from = 0) {
    if (!r.hi) return 0;
    for (uintptr_t a = std::max(r.lo, from) & ~(uintptr_t)7; a + 8 <= r.hi; a += 8) {
        uint64_t x = *(const uint64_t*)a;
        if (x == v || x == v2) return a;
    }
    return 0;
}

static uintptr_t typeinfo_for_name(uintptr_t s) {
    // type_info = { vptr, name } (Apple arm64: the name pointer may have bit 63 set = non-unique RTTI)
    for (const Range* r : {&g_img.dconst, &g_img.dataconst2}) {
        uintptr_t a = scan_qword(*r, s, s | (1ull << 63));
        if (a) return a - 8;
    }
    return 0;
}

uintptr_t find_typeinfo(const char* mangled) {
    size_t n = strlen(mangled);
    // every copy of the name (the same text can also be another literal): the one a type_info points to
    // (second pass: the name may be the tail of a longer string - the linker merges them)
    for (bool whole : {true, false})
        for (Range r : {g_img.tconst, g_img.cstrings, Range{g_img.text.hi, g_img.dconst.lo}}) {
            while (r.hi && r.lo < r.hi) {
                uintptr_t s = find_string(r, mangled, n, whole);
                if (!s) break;
                if (uintptr_t ti = typeinfo_for_name(s)) return ti;
                r.lo = s + 1;
            }
        }
    return 0;
}

uintptr_t* find_vtable(const char* mangled) {
    uintptr_t ti = find_typeinfo(mangled);
    if (!ti) return nullptr;
    for (const Range* r : {&g_img.dconst, &g_img.dataconst2}) {
        for (uintptr_t from = 0;;) {
            uintptr_t a = scan_qword(*r, ti, ti, from);
            if (!a) break;
            // vtable: { offset-to-top = 0, typeinfo, functions... }
            if (a >= r->lo + 8 && *(const int64_t*)(a - 8) == 0 && is_code(*(const uint64_t*)(a + 8))) return (uintptr_t*)(a + 8);
            from = a + 8;
        }
    }
    return nullptr;
}

const char* class_name_of(const void* object) {
    if (!object || ((uintptr_t)object & 7) || !emu_readable(object, 8)) return nullptr;
    uintptr_t vt = *(const uintptr_t*)object;
    if (!g_img.dconst.contains(vt - 16, 16) && !g_img.dataconst2.contains(vt - 16, 16)) return nullptr;
    uintptr_t ti = *(const uintptr_t*)(vt - 8);
    if (!g_img.dconst.contains(ti, 16) && !g_img.dataconst2.contains(ti, 16)) return nullptr;
    uintptr_t name = *(const uintptr_t*)(ti + 8) & ~(1ull << 63);
    if (!g_img.image.contains(name)) return nullptr;
    return (const char*)name;
}

uintptr_t hook_vtable(uintptr_t* vt, int slot, void* replacement) {
    if (!vt) return 0;
    uintptr_t old = vt[slot];
    if (!is_code(old) && old != (uintptr_t)replacement) {
        CE_LOG("hook_vtable: slot %d of %p is not code (%llx)", slot, (void*)vt, (unsigned long long)old);
        return 0;
    }
    __atomic_store_n(&vt[slot], (uintptr_t)replacement, __ATOMIC_RELEASE);
    return old;
}

std::string data_dir() {
    const char* home = getenv("HOME");
    std::string h = home && *home ? home : "/var/mobile/Containers/Data/Application/5E6F7A8B-0000-4000-8000-000000016200";
    return h + "/CustomEmotes";
}

}  // namespace ce
