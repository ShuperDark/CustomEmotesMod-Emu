# CustomEmotesMod for the iOS MCPE (v1.26.62) Emulator.
# Builds an arm64 Mach-O dylib (the game's format) and installs it into the emulator's mods folder.
cmake_minimum_required(VERSION 3.20)
project(CustomEmotesMod C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_C_STANDARD 11)

# the emotes (emotes/emotes.json + their clips and sounds) -> the resource pack data
file(GLOB_RECURSE EMOTE_FILES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/emotes/*")
set(EMOTE_DATA "${CMAKE_CURRENT_BINARY_DIR}/generated/emote_data.cpp")
add_custom_command(OUTPUT "${EMOTE_DATA}"
    COMMAND py -I "${CMAKE_CURRENT_SOURCE_DIR}/tools/build_pack.py" "${CMAKE_CURRENT_SOURCE_DIR}/emotes/emotes.json" "${EMOTE_DATA}"
    DEPENDS ${EMOTE_FILES} "${CMAKE_CURRENT_SOURCE_DIR}/tools/build_pack.py" "${CMAKE_CURRENT_SOURCE_DIR}/tools/convert_emote.py"
            "${CMAKE_CURRENT_SOURCE_DIR}/tools/unityanim.py" "${CMAKE_CURRENT_SOURCE_DIR}/tools/thumbnail.py"
    COMMENT "Converting the emotes")

set(SRC
    src/main.cpp
    src/core.cpp
    src/emotes.cpp
    "${EMOTE_DATA}"
)

add_library(CustomEmotesMod SHARED ${SRC})
target_include_directories(CustomEmotesMod PRIVATE include src)
target_compile_options(CustomEmotesMod PRIVATE -Wall -Wno-unused-function -fvisibility=hidden)
set_target_properties(CustomEmotesMod PROPERTIES PREFIX "" SUFFIX ".dylib")

# Emulator data folder (the mod goes to <data>/mods). Change it if you start the emulator with --data.
set(MCPE_DATA_DIR "$ENV{LOCALAPPDATA}/iOS-MCPE-1.26.62" CACHE PATH "iOS MCPE emulator data folder")
add_custom_command(TARGET CustomEmotesMod POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E make_directory "${MCPE_DATA_DIR}/mods"
    COMMAND ${CMAKE_COMMAND} -E copy "$<TARGET_FILE:CustomEmotesMod>" "${MCPE_DATA_DIR}/mods/"
    COMMENT "Installing CustomEmotesMod into ${MCPE_DATA_DIR}/mods")
