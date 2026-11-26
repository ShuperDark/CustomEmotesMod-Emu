// The mod's data, generated from emotes/emotes.json by tools/build_pack.py (into the build folder:
// generated/emote_data.cpp).
#pragma once

namespace ce::data {

struct File {
    const char* path;
    const unsigned char* data;
    unsigned size;
};

struct EmoteInfo {
    const char* id;
    const char* piece_id;  // the emote's persona piece (UUID)
    const char* slot_of;   // the built-in emote whose emote slot it takes in the player's profile
    float length;          // seconds
    const unsigned char* sound;  // the sound file's bytes (.ogg / .mp3 / .wav), sound_len = 0: none
    unsigned sound_len;
    const char* store_item;  // the emote as an item of the store's layout pages (JSON)
    const char* thumb_url;   // its thumbnail's URL (answered by the mod)
    const unsigned char* thumb;  // the thumbnail (PNG)
    unsigned thumb_len;
};

extern const char kPackUuid[];
extern const char kPackVersion[];  // "[1, 0, 0]"
extern const File kPackFiles[];     // the resource pack (thumbnails, names)
extern const int kPackFileCount;
extern const File kPersonaFiles[];  // for the game's persona pack (the emotes' pieces)
extern const int kPersonaFileCount;
extern const char* const kPersonaContents[];  // their paths for the persona pack's contents.json
extern const int kPersonaContentCount;
extern const EmoteInfo kEmotes[];
extern const int kEmoteCount;

}  // namespace ce::data
