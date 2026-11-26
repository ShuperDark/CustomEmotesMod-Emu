// CustomEmotesMod for the iOS MCPE (v1.26.62) Emulator: emotes converted from VRChat (Unity humanoid
// animations) to Minecraft Bedrock emotes, played from the game's emote wheel (see README.md).
#include "core.h"
#include "emotes.h"

__attribute__((constructor)) static void custom_emotes_init() {
    using namespace ce;
    if (!init_image()) {
        CE_LOG("the game's image was not found");
        return;
    }
    install_files();  // (before the game starts: it reads the packs while it loads)
    if (!install_hooks()) CE_LOG("some hooks failed (unsupported game version?)");
    load_sounds();
}
