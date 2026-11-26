// Custom emotes for Minecraft 1.26.62 (iOS) on the emulator, played from the game's own emote wheel
// (B key / the emote button) like the built-in Wave or Clapping.
//
// The emotes are "persona_emote" pieces, the format of the game's built-in emotes: an animation of
// the player model (converted from a Unity humanoid clip by tools/convert_emote.py), name, chat message
// and thumbnail. The mod adds them to the game's persona pack (where the built-in emotes are) for the run
// (emu_bundle_write: the app on the disk is not changed), and a resource pack with their thumbnails and
// names.
//
// The game accepts only the pieces of a list built into it (the default characters' clothes and the 4
// built-in emotes) besides the pieces the player bought: an appearance with any other piece is rejected
// (the player turns into Steve and the emote wheel is empty). The emotes' pieces are added to that list
// (a std::set<mce::UUID> made by the game's initializers).
//
// The dressing room ("Change Emotes") lists the emotes of a page of the store's layout service (the
// player's catalog offers): the mod adds an item for each emote to that page's "owned emotes" when the
// game downloads it (emu_http_add_body_filter), and answers the thumbnail's URL of the item itself
// (emu_http_add_local_response). The emotes can then be equipped and taken off there like the others.
// The first time, the mod also equips them in the player's profile (<com.mojang>/ud*.dat: the emote slot
// of the built-in emote emotes.json "replaces"; the original is kept in <HOME>/CustomEmotes/backup).
//
// The game does the rest like for its own emotes: the wheel shows the emote's name and thumbnail, it plays
// the animation, shows the chat message, sends the emote to the other players and stops it when the player
// moves. The mod plays the emote's sound (LocalPlayer::playEmote) and stops it with the emote.
#include "emotes.h"

#include "core.h"
#include "emote_data.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <dirent.h>
#include <set>
#include <string>
#include <strings.h>
#include <sys/stat.h>
#include <vector>

extern "C" {
typedef struct objc_class* Class;
typedef struct objc_object* id;
typedef struct objc_selector* SEL;
typedef struct objc_method* Method;
typedef void (*IMP)(void);
Class objc_getClass(const char* name);
SEL sel_registerName(const char* name);
Method class_getInstanceMethod(Class c, SEL s);
IMP method_setImplementation(Method m, IMP imp);
id objc_msgSend(id, SEL, ...);
}

namespace ce {
namespace {

// ---------------------------------------------------------------- addresses (Minecraft 1.26.62 iOS)
constexpr uintptr_t kDefaultPieces = 0x1121B0958;   // std::set<mce::UUID>: the built-in pieces (InitFunc_20201)
constexpr uintptr_t kUuidFromString = 0x10EC50C20;  // mce::UUID fromString(const char*, size_t)
constexpr uintptr_t kGameAllocator = 0x111F75060;   // the allocator object of the set's nodes
constexpr uintptr_t kActorGetFlag = 0x10D3C3164;    // bool (actor + 8, ActorFlags)
constexpr int kFlagEmoting = 92;                    // ActorFlags::EMOTING (query.is_emoting)
constexpr int kLocalPlayerPlayEmote = 207;          // LocalPlayer vtable: playEmote(const std::string& piece, bool)
constexpr int kLocalPlayerTick = 25;                // LocalPlayer vtable: normalTick
constexpr const char* kPersonaPack = "data/resource_packs/persona";

uintptr_t slide() { return (uintptr_t)emu_game_base() - 0x100000000ull; }

double now() {
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

// ---------------------------------------------------------------- files
bool write_file(const std::string& path, const void* data, size_t n) {
    if (FILE* f = fopen(path.c_str(), "rb")) {  // (unchanged: leave it)
        std::string old(n + 1, '\0');
        size_t r = fread(old.data(), 1, n + 1, f);
        fclose(f);
        if (r == n && memcmp(old.data(), data, n) == 0) return true;
    }
    std::string tmp = path + ".tmp";
    FILE* f = fopen(tmp.c_str(), "wb");
    bool ok = f && fwrite(data, 1, n, f) == n;
    if (f) ok = fclose(f) == 0 && ok;
    if (ok) {
        remove(path.c_str());
        ok = rename(tmp.c_str(), path.c_str()) == 0;
    }
    if (!ok) CE_LOG("cannot write %s", path.c_str());
    return ok;
}

bool read_file(const std::string& path, std::string& out) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    out.clear();
    char buf[65536];
    size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) out.append(buf, n);
    fclose(f);
    return true;
}

void mkdirs_for(const std::string& file) {
    for (size_t i = 1; i < file.size(); i++)
        if (file[i] == '/') mkdir(file.substr(0, i).c_str(), 0755);
}

std::string home_dir() {
    const char* h = getenv("HOME");
    return h && *h ? h : "/var/mobile/Containers/Data/Application/5E6F7A8B-0000-4000-8000-000000016200";
}

std::string bundle_dir() {
    id b = objc_msgSend((id)objc_getClass("NSBundle"), sel_registerName("mainBundle"));
    id p = b ? objc_msgSend(b, sel_registerName("bundlePath")) : nullptr;
    const char* s = p ? (const char*)objc_msgSend(p, sel_registerName("UTF8String")) : nullptr;
    return s && *s ? s : "/var/containers/Bundle/Application/7A1B2C3D-0000-4000-8000-000000016200/minecraftpe.app";
}

bool write_bundle(const std::string& rel, const void* data, size_t n) {
    if (emu_bundle_write(rel.c_str(), data, n) == 0) return true;
    CE_LOG("cannot add %s to the app", rel.c_str());
    return false;
}

// the persona pack's contents.json lists its files: the game finds the pieces through it
bool add_contents() {
    std::string rel = std::string(kPersonaPack) + "/contents.json", s;
    if (!read_file(bundle_dir() + "/" + rel, s)) {
        CE_LOG("cannot read %s", rel.c_str());
        return false;
    }
    size_t c = s.find("\"content\"");
    size_t b = c == std::string::npos ? c : s.find('[', c);
    if (b == std::string::npos) {
        CE_LOG("unexpected %s", rel.c_str());
        return false;
    }
    std::string add;
    for (int i = 0; i < data::kPersonaContentCount; i++) {
        std::string q = std::string("\"") + data::kPersonaContents[i] + "\"";
        if (s.find(q) == std::string::npos) add += "\n        {\n            \"path\": " + q + "\n        },";
    }
    if (add.empty()) return true;
    s.insert(b + 1, add);
    return write_bundle(rel, s.data(), s.size());
}

// <com.mojang>/minecraftpe/global_resource_packs.json: the pack first (the highest priority)
bool enable_global_pack(const std::string& com) {
    std::string path = com + "/minecraftpe/global_resource_packs.json", s;
    read_file(path, s);
    if (s.find(data::kPackUuid) != std::string::npos) return true;
    std::string entry = std::string("{\"pack_id\":\"") + data::kPackUuid + "\",\"version\":" + data::kPackVersion + "}";
    size_t b = s.find('[');
    if (b == std::string::npos) {
        s = "[" + entry + "]\n";
    } else {
        size_t n = s.find_first_not_of(" \t\r\n", b + 1);
        bool empty = n == std::string::npos || s[n] == ']';
        s.insert(b + 1, empty ? entry : entry + ",");
    }
    mkdirs_for(path);
    CE_LOG("turned on the resource pack in global_resource_packs.json");
    return write_file(path, s.data(), s.size());
}

// the player's profiles (<com.mojang>/ud*.dat: the persona appearances, "<piece>/de" = an equipped
// built-in emote): each emote goes into the emote slot of its built-in emote. The text is changed in
// place (the rest of the file stays as the game wrote it). The first time, the file is copied to
// <HOME>/CustomEmotes/backup.
void equip_in_profiles(const std::string& com) {
    std::string done = home_dir() + "/CustomEmotes/equipped";  // (only once: later the player decides in the dressing room)
    std::string listed;
    read_file(done, listed);
    DIR* d = opendir(com.c_str());
    if (!d) return;
    std::vector<std::string> files;
    while (dirent* e = readdir(d)) {
        std::string n = e->d_name;
        if (n.size() > 6 && n.compare(0, 2, "ud") == 0 && n.compare(n.size() - 4, 4, ".dat") == 0) files.push_back(n);
    }
    closedir(d);
    for (const std::string& n : files) {
        std::string path = com + "/" + n, s;
        if (!read_file(path, s)) continue;
        std::string orig = s;
        for (int i = 0; i < data::kEmoteCount; i++) {
            if (listed.find(data::kEmotes[i].piece_id) != std::string::npos) continue;
            std::string mine = std::string(data::kEmotes[i].piece_id) + "/de";
            if (s.find(mine) != std::string::npos) continue;  // (equipped already)
            std::string slot = std::string(data::kEmotes[i].slot_of) + "/de";
            for (size_t p = s.find(slot); p != std::string::npos; p = s.find(slot, p + mine.size())) s.replace(p, slot.size(), mine);
        }
        if (s == orig) continue;
        std::string backup = home_dir() + "/CustomEmotes/backup/" + n;
        if (FILE* f = fopen(backup.c_str(), "rb")) {
            fclose(f);
        } else {
            mkdirs_for(backup);
            write_file(backup, orig.data(), orig.size());
        }
        if (write_file(path, s.data(), s.size())) CE_LOG("equipped the emotes in the profile %s", n.c_str());
    }
    std::string all = listed;
    for (int i = 0; i < data::kEmoteCount; i++)
        if (all.find(data::kEmotes[i].piece_id) == std::string::npos) all += std::string(data::kEmotes[i].piece_id) + "\n";
    if (all != listed) {
        mkdirs_for(done);
        write_file(done, all.data(), all.size());
    }
}

// ---------------------------------------------------------------- the dressing room's page
// the store's page DressingRoom_Emotes (compact JSON): the first item list after the header
// "dr.collector_title.owned" gets the emotes' items (and its counts grow by as many)
void* dressing_room_page(const char* url, const void* body, size_t len, size_t* out_len) {
    std::string s((const char*)body, len);
    size_t h = s.find("\"dr.collector_title.owned\"");
    size_t items = h == std::string::npos ? h : s.find("\"items\":[", h);
    if (items == std::string::npos) {
        CE_LOG("the dressing room page has no owned emotes list");
        return nullptr;
    }
    items += 9;
    std::string add;
    int n = 0;
    for (int i = 0; i < data::kEmoteCount; i++) {
        if (s.find(std::string("\"uuid\":\"") + data::kEmotes[i].piece_id + "\"") != std::string::npos) continue;  // (owned for real)
        add += std::string(data::kEmotes[i].store_item) + ",";
        n++;
    }
    if (!n) return nullptr;
    bool empty = s.compare(items, 1, "]") == 0;
    if (empty) add.pop_back();
    s.insert(items, add);
    for (const char* key : {"\"totalItems\":", "\"maxOffers\":"}) {
        size_t k = s.find(key, items + add.size());
        if (k == std::string::npos) continue;
        k += strlen(key);
        size_t e = k;
        while (e < s.size() && s[e] >= '0' && s[e] <= '9') e++;
        if (e == k) continue;
        s.replace(k, e - k, std::to_string(atoi(s.substr(k, e - k).c_str()) + n));
    }
    void* out = malloc(s.size());
    memcpy(out, s.data(), s.size());
    *out_len = s.size();
    CE_LOG("added %d emote(s) to the dressing room", n);
    return out;
}

void install_dressing_room() {
    emu_http_add_body_filter("/layout/pages/DressingRoom_Emotes", &dressing_room_page);
    for (int i = 0; i < data::kEmoteCount; i++)
        emu_http_add_local_response(data::kEmotes[i].thumb_url, data::kEmotes[i].thumb, data::kEmotes[i].thumb_len, "image/png");
}

// ---------------------------------------------------------------- the game's built-in pieces
struct Uuid {
    uint64_t a, b;
};
struct UuidLess {
    bool operator()(const Uuid& x, const Uuid& y) const { return x.a < y.a || (x.a == y.a && x.b < y.b); }
};
// the set's nodes come from the game's allocator (the game frees them with it when it exits)
template <class T>
struct GameAlloc {
    using value_type = T;
    GameAlloc() = default;
    template <class U>
    GameAlloc(const GameAlloc<U>&) {}
    static void* obj() { return (void*)(kGameAllocator + slide()); }
    T* allocate(size_t n) {
        void* o = obj();
        return (T*)((void* (*)(void*, size_t))(*(uintptr_t**)o)[2])(o, n * sizeof(T));
    }
    void deallocate(T* p, size_t) {
        void* o = obj();
        ((void (*)(void*, void*))(*(uintptr_t**)o)[3])(o, p);
    }
    template <class U>
    bool operator==(const GameAlloc<U>&) const { return true; }
};
using PieceSet = std::set<Uuid, UuidLess, GameAlloc<Uuid>>;

void register_pieces() {
    auto parse = (Uuid(*)(const char*, size_t))(kUuidFromString + slide());
    PieceSet* set = (PieceSet*)(kDefaultPieces + slide());
    size_t before = set->size();
    if (before < 10 || before > 1000) {  // (not the expected set: another version of the game?)
        CE_LOG("the built-in piece list looks wrong (%zu entries), the emotes are not added", before);
        return;
    }
    for (int i = 0; i < data::kEmoteCount; i++) set->insert(parse(data::kEmotes[i].piece_id, strlen(data::kEmotes[i].piece_id)));
    CE_LOG("built-in persona pieces: %zu -> %zu", before, set->size());
}

// -[minecraftpeAppDelegate application:didFinishLaunchingWithOptions:]: after the game's static
// initializers (they build the list) and before it loads the player's appearance
using LaunchFn = bool (*)(id, SEL, id, id);
LaunchFn o_launch = nullptr;
bool my_launch(id self, SEL cmd, id app, id options) {
    register_pieces();
    return o_launch(self, cmd, app, options);
}

// ---------------------------------------------------------------- sounds
std::vector<int> g_sounds;
int g_voice = 0;
int g_voice_emote = -1;
double g_voice_start = 0;
void* g_voice_player = nullptr;

void stop_sound() {
    if (g_voice) emu_sound_stop(g_voice);
    g_voice = 0;
    g_voice_emote = -1;
}

int emote_of_piece(const std::string& piece) {
    for (int i = 0; i < data::kEmoteCount; i++)
        if (strcasecmp(piece.c_str(), data::kEmotes[i].piece_id) == 0) return i;
    return -1;
}

// LocalPlayer::playEmote(const std::string& pieceId, bool): the player chose an emote in the wheel
using PlayEmoteFn = void (*)(void*, const std::string&, bool);
uintptr_t o_play_emote = 0;
void hk_play_emote(void* self, const std::string& piece, bool b) {
    ((PlayEmoteFn)o_play_emote)(self, piece, b);
    stop_sound();
    int e = emote_of_piece(piece);
    if (e < 0) return;
    CE_LOG("playing %s", data::kEmotes[e].id);
    if (e < (int)g_sounds.size() && g_sounds[e]) {
        g_voice = emu_sound_play(g_sounds[e], 1.0f);
        g_voice_emote = e;
        g_voice_start = now();
        g_voice_player = self;
    }
}

// LocalPlayer::normalTick: the sound stops with the emote (the player moved, another emote, its end)
using TickFn = void (*)(void*);
uintptr_t o_lp_tick = 0;
void hk_lp_tick(void* self) {
    ((TickFn)o_lp_tick)(self);
    if (g_voice_emote < 0 || self != g_voice_player) return;
    auto flag = (bool (*)(void*, int))(kActorGetFlag + slide());
    if (!flag((uint8_t*)self + 8, kFlagEmoting) && now() - g_voice_start > 0.5) {
        CE_LOG("the emote ended");
        stop_sound();
    }
}

}  // namespace

bool install_files() {
    // the resource pack (thumbnails, names) in the game's resource_packs folder, as a global pack
    std::string com = home_dir() + "/Documents/games/com.mojang";
    bool ok = true;
    for (int i = 0; i < data::kPackFileCount; i++) {
        std::string p = com + "/resource_packs/CustomEmotes/" + data::kPackFiles[i].path;
        mkdirs_for(p);
        ok = write_file(p, data::kPackFiles[i].data, data::kPackFiles[i].size) && ok;
    }
    ok = enable_global_pack(com) && ok;
    // the emotes' pieces in the persona pack (for this run)
    for (int i = 0; i < data::kPersonaFileCount; i++)
        ok = write_bundle(std::string(kPersonaPack) + "/" + data::kPersonaFiles[i].path, data::kPersonaFiles[i].data,
                          data::kPersonaFiles[i].size) && ok;
    ok = add_contents() && ok;
    equip_in_profiles(com);
    CE_LOG("files %s (%d emotes)", ok ? "installed" : "NOT installed", data::kEmoteCount);
    return ok;
}

bool install_hooks() {
    install_dressing_room();
    Class c = objc_getClass("minecraftpeAppDelegate");
    Method m = c ? class_getInstanceMethod(c, sel_registerName("application:didFinishLaunchingWithOptions:")) : nullptr;
    if (m) o_launch = (LaunchFn)method_setImplementation(m, (IMP)&my_launch);
    uintptr_t* vt = find_vtable("11LocalPlayer");
    o_play_emote = hook_vtable(vt, kLocalPlayerPlayEmote, (void*)&hk_play_emote);
    o_lp_tick = hook_vtable(vt, kLocalPlayerTick, (void*)&hk_lp_tick);
    CE_LOG("hooks: app launch %s, LocalPlayer playEmote %s, tick %s", o_launch ? "ok" : "FAILED", o_play_emote ? "ok" : "FAILED",
           o_lp_tick ? "ok" : "FAILED");
    return o_launch && o_play_emote && o_lp_tick;
}

bool load_sounds() {
    g_sounds.assign(data::kEmoteCount, 0);
    for (int i = 0; i < data::kEmoteCount; i++) {
        const data::EmoteInfo& e = data::kEmotes[i];
        if (!e.sound_len) continue;
        g_sounds[i] = emu_sound_load(e.sound, e.sound_len);
        if (!g_sounds[i]) CE_LOG("cannot decode the sound of %s", e.id);
    }
    return true;
}

}  // namespace ce
