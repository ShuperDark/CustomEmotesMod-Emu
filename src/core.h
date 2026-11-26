// CustomEmotes core (from ShupaClient): logging, the game's image (Mach-O sections), RTTI lookups and vtable hooks.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

#include "emu_mod.h"

#define CE_LOG(...) EMU_LOGF("[CustomEmotes] " __VA_ARGS__)

namespace ce {

struct Range {
    uintptr_t lo = 0, hi = 0;
    bool contains(uintptr_t a, size_t n = 1) const { return a >= lo && a + n >= a && a + n <= hi; }
};

struct Image {
    uintptr_t base = 0;
    Range text;        // __TEXT,__text
    Range cstrings;    // __TEXT,__cstring
    Range tconst;      // __TEXT,__const (RTTI names live here or in __cstring)
    Range dconst;      // __DATA_CONST,__const (vtables, typeinfo)
    Range dataconst2;  // __DATA,__const
    Range image;       // whole mapped image
};
const Image& game();
bool init_image();

// RTTI: the type_info object of a class ("11LocalPlayer"), and its primary vtable (address point).
uintptr_t find_typeinfo(const char* mangled);
uintptr_t* find_vtable(const char* mangled);
const char* class_name_of(const void* object);  // demangled-ish name of a polymorphic object's class (nullptr if unknown)
bool is_code(uintptr_t a);

// Replaces vtable[slot]; returns the previous entry (0 on failure).
uintptr_t hook_vtable(uintptr_t* vt, int slot, void* replacement);

template <class T>
inline T& at(const void* p, size_t off) { return *reinterpret_cast<T*>(reinterpret_cast<uintptr_t>(p) + off); }

std::string data_dir();  // <HOME>/CustomEmotes (the mod's files)

}  // namespace ce
