// The custom emotes: their files in the game's folders, the game hooks and the sounds.
#pragma once

namespace ce {

bool install_files();  // the pieces, the resource pack, the profile (before the game loads them)
bool install_hooks();  // the built-in piece list, LocalPlayer::playEmote and tick (sounds)
bool load_sounds();

}  // namespace ce
