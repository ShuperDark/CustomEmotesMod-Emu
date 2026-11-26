# Builds the mod's data from emotes/emotes.json and writes it as C++ source (the mod hands the files to
# the game when it starts):
#   - each emote as a new "persona_emote" piece (the format of the game's built-in emotes) for the
#     game's persona pack (<app>/data/resource_packs/persona), added for the run by emu_bundle_write
#     (the app on the disk is not changed):
#       pieces/emote_<id>/<id>.animation.json   the animation (converted by convert_emote.py)
#       pieces/emote_<id>/<id>.meta.json        piece id, type persona_emote, the animation
#       pieces/emote_<id>/<id>.store_info.json  name (a text key) and thumbnail
#       pieces/emote_<id>/texts/*.lang          name (emote wheel) and chat message when it is played
#       __brarchive/...                         the same packed (the game reads these)
#     and the paths of the loose files, for the pack's contents.json
#   - a resource pack (turned on as a global pack): the thumbnails and the names
#   - the sounds (played by the mod in sync with the emote)
#   - for the dressing room ("Change Emotes"): its "owned emotes" come from the store's layout page, so
#     the mod adds an item for each emote to that page (store_item: the offer's JSON, like the store's)
#     and answers its thumbnail's URL itself
# The first time, the mod also equips each emote in the player's profile (the emote slot of the built-in
# emote "replaces").
#
#   py tools/build_pack.py <emotes.json> <out.cpp>
import argparse
import io
import json
import os
import struct
import uuid
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import convert_emote  # noqa: E402
import thumbnail  # noqa: E402

PACK_UUID = '095c801b-725e-4002-a322-2467ec24a6f1'
MODULE_UUID = 'b57e94c6-a661-47c4-953c-39122ba6ddb1'
PACK_VERSION = [1, 0, 0]
# the languages of the game's built-in emote texts
LANGS = ['bg_BG', 'cs_CZ', 'da_DK', 'de_DE', 'el_GR', 'en_GB', 'en_US', 'es_ES', 'es_MX', 'fi_FI', 'fr_CA', 'fr_FR', 'hu_HU',
         'id_ID', 'it_IT', 'ja_JP', 'ko_KR', 'nb_NO', 'nl_NL', 'pl_PL', 'pt_BR', 'pt_PT', 'ru_RU', 'sk_SK', 'sv_SE', 'tr_TR',
         'uk_UA', 'zh_CN', 'zh_TW']


# the built-in emotes: piece id, folder and file name in the persona pack ("replaces": their emote slot)
BUILT_IN = {
    'wave': ('4c8ae710-df2e-47cd-814d-cc7bf21a3d67', 'emote_wave', 'overhead_wave'),
    'clap': ('9a469a61-c83b-4ba9-b507-bdbe64430582', 'emote_simpleClap', 'basic_clap'),
    'point': ('ce5c0300-7f03-455d-aaf1-352e4927b54d', 'emote_overThere', 'communication_point'),
    'follow_me': ('17428c4c-3813-4ea1-b3a9-d6a32f83afca', 'emote_followMe', 'communication_follow_me'),
}


def brarchive(files):
    """The game's packed folder: {u64 magic, u32 count, u32 version 1}, 256-byte entries {u8 name length,
    name, ..., u32 offset at +248, u32 size at +252}, then the files' data."""
    head = struct.pack('<QII', 0x267052a0b125277d, len(files), 1)
    ents, data = b'', b''
    for name, b in files:
        n = name.encode('utf-8')
        assert len(n) < 247, name
        ents += (bytes([len(n)]) + n).ljust(248, b'\0') + struct.pack('<II', len(data), len(b))
        data += b
    return head + ents + data


def c_bytes(name, data):
    out = [f'static const unsigned char {name}[{max(1, len(data))}] = {{']
    for i in range(0, len(data), 32):
        out.append(','.join(str(b) for b in data[i:i + 32]) + ',')
    if not data:
        out.append('0')
    out.append('};')
    return '\n'.join(out)


def cstr(s):
    return json.dumps(s, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('emotes')
    ap.add_argument('out')
    a = ap.parse_args()
    base = os.path.dirname(os.path.abspath(a.emotes))
    spec = json.load(open(a.emotes, encoding='utf-8'))['emotes']

    pack = []     # (path in the global resource pack, bytes)
    persona = []  # (path in the persona pack, bytes)
    loose = []    # persona pack paths for its contents.json
    names = {'ja_JP': [], 'en_US': []}
    infos = []
    used = set()
    for i, e in enumerate(spec):
        eid, pid = e['id'], e['piece_id']
        replaces = e.get('replaces', 'wave')
        if replaces not in BUILT_IN or replaces in used:
            sys.exit(f'{eid}: "replaces" must be one of {list(BUILT_IN)}, each at most once')
        used.add(replaces)
        anim_name = f'animation.custom_emotes.{eid}'
        anim_path = os.path.join(base, e['anim'])
        anim = convert_emote.convert(anim_path, anim_name)
        anim['loop'] = False  # (the game ends the emote at the end of its animation)
        anim['override_previous_animation'] = True
        files = [
            (f'{eid}.animation.json', json.dumps({'format_version': '1.8.0', 'animations': {anim_name: anim}}, separators=(',', ':')).encode()),
            (f'{eid}.meta.json', json.dumps({'piece_id': pid, 'piece_name': f'custom_emotes_{eid}', 'piece_type': 'persona_emote',
                                             'animation_sources': [{'name': anim_name, 'animationFile': f'{eid}.animation.json'}]}).encode()),
            (f'{eid}.store_info.json', json.dumps({'piece_store_name': f'custom_emotes.{eid}.name',
                                                   'piece_thumbnail': f'textures/persona_thumbnails/custom_emotes_{eid}_thumbnail_0'}).encode()),
        ]
        texts = []
        for lang in LANGS:
            if lang == 'ja_JP':
                t = f'persona.offer.title={e["name_ja"]}\npersona.emote.chat_message=@ が &{e["name_ja"]}& をしています。\n'
            else:
                t = f'persona.offer.title={e["name_en"]}\npersona.emote.chat_message=@ is doing &{e["name_en"]}&.\n'
            texts.append((f'{lang}.lang', ('\ufeff' + t).encode('utf-8')))
        d = f'pieces/emote_{eid}'
        for n, b in files:
            persona.append((f'{d}/{n}', b))
            loose.append(f'{d}/{n}')
        for n, b in texts:
            persona.append((f'{d}/texts/{n}', b))
            loose.append(f'{d}/texts/{n}')
        persona.append((f'__brarchive/pieces/emote_{eid}.brarchive', brarchive(files)))
        persona.append((f'__brarchive/pieces/emote_{eid}/texts.brarchive', brarchive(texts)))
        png = io.BytesIO()
        thumbnail.render(anim_path, float(e.get('thumbnail_time', 0.0)), png)
        pack.append((f'textures/persona_thumbnails/custom_emotes_{eid}_thumbnail_0.png', png.getvalue()))
        names['ja_JP'].append(f'custom_emotes.{eid}.name={e["name_ja"]}')
        names['en_US'].append(f'custom_emotes.{eid}.name={e["name_en"]}')
        sound = open(os.path.join(base, e['sound']), 'rb').read() if e.get('sound') else b''
        thumb_url = f'https://custom-emotes.mod.invalid/{eid}_thumbnail_0.png'
        image = {'tag': 'Thumbnail', 'type': 'Thumbnail', 'url': thumb_url, 'urlWithResolution': thumb_url}
        store_item = {  # (like the store's items of the built-in emotes)
            'id': str(uuid.uuid5(uuid.NAMESPACE_URL, 'custom-emotes-offer:' + pid)),
            'contentType': 'PersonaDurable', 'title': e['name_en'], 'description': '', 'creatorName': 'CustomEmotesMod',
            'thumbnail': image,
            'price': {'listPrice': 0, 'realmsInfo': {'inRealmsPlus': False}, 'currencyId': 'ecd19d3c-7635-402c-a185-eb11cb6c6946',
                      'virtualCurrencyType': 'Minecoin'},
            'linksToInfo': {'linksTo': '', 'linkType': 'pageId', 'displayType': 'store_layout.store_data_driven_screen', 'navigateInPlace': False},
            'creatorPage': '',
            'statistics': {'skins': 0, 'worlds': 0, 'textures': 0, 'behaviors': 0, 'addOns': 0, 'audio': 0},
            'flags': [], 'pieceType': 'persona_emote', 'rarity': 'common', 'ownership': 'NotOwned', 'packType': 'Persona',
            'packIdentity': [{'type': 'persona_piece', 'uuid': pid, 'version': '1.0.0'}],
            'images': [image], 'platformRestricted': False, 'startDate': '2020-04-16T17:00:00Z', 'subscription': [],
            'thumbnailPreviewOnly': False, 'isGiftable': False,
        }
        infos.append((eid, pid, BUILT_IN[replaces][0], anim['animation_length'], sound,
                      json.dumps(store_item, separators=(',', ':'), ensure_ascii=False), thumb_url, png.getvalue()))
        print(f'emote {i}: {eid} ({pid}, in the slot of {replaces}) {anim["animation_length"]} s, '
              f'{len(files[0][1])} bytes of animation, {len(sound)} bytes of sound')
    for lang in LANGS:  # the names, in every language (English where there is no translation)
        lines = names['ja_JP'] if lang == 'ja_JP' else names['en_US']
        pack.append((f'texts/{lang}.lang', ('\n'.join(lines) + '\n').encode('utf-8')))
    manifest = {
        'format_version': 2,
        'header': {
            'name': 'Custom Emotes',
            'description': 'CustomEmotesMod (iOS MCPE 1.26.62 Emulator): thumbnails and names of the custom emotes',
            'uuid': PACK_UUID,
            'version': PACK_VERSION,
            'min_engine_version': [1, 21, 0],
        },
        'modules': [{'type': 'resources', 'uuid': MODULE_UUID, 'version': PACK_VERSION}],
    }
    pack.insert(0, ('manifest.json', json.dumps(manifest, indent=2).encode()))

    parts = ['// Generated by tools/build_pack.py from emotes/emotes.json - do not edit.', '#include "emote_data.h"', '',
             'namespace ce::data {', 'namespace {']
    for k, (_, b) in enumerate(pack):
        parts.append(c_bytes(f'kPack{k}', b))
    for k, (_, b) in enumerate(persona):
        parts.append(c_bytes(f'kPersona{k}', b))
    for k, (_, _, _, _, s, _, _, th) in enumerate(infos):
        parts.append(c_bytes(f'kSound{k}', s))
        parts.append(c_bytes(f'kThumb{k}', th))
    parts.append('}  // namespace')
    parts.append(f'const char kPackUuid[] = {cstr(PACK_UUID)};')
    parts.append(f'const char kPackVersion[] = {cstr(json.dumps(PACK_VERSION))};')
    parts.append('const File kPackFiles[] = {')
    parts += [f'    {{{cstr(p)}, kPack{k}, {len(b)}u}},' for k, (p, b) in enumerate(pack)]
    parts.append('};')
    parts.append(f'const int kPackFileCount = {len(pack)};')
    parts.append('const File kPersonaFiles[] = {')
    parts += [f'    {{{cstr(p)}, kPersona{k}, {len(b)}u}},' for k, (p, b) in enumerate(persona)]
    parts.append('};')
    parts.append(f'const int kPersonaFileCount = {len(persona)};')
    parts.append('const char* const kPersonaContents[] = {')
    parts += [f'    {cstr(p)},' for p in loose]
    parts.append('};')
    parts.append(f'const int kPersonaContentCount = {len(loose)};')
    parts.append('const EmoteInfo kEmotes[] = {')
    for k, (eid, pid, slot, length, s, item, url, th) in enumerate(infos):
        parts.append(f'    {{{cstr(eid)}, {cstr(pid)}, {cstr(slot)}, {length}f, kSound{k}, {len(s)}u, {cstr(item)}, {cstr(url)}, kThumb{k}, {len(th)}u}},')
    parts.append('};')
    parts.append(f'const int kEmoteCount = {len(infos)};')
    parts.append('}  // namespace ce::data')
    text = '\n'.join(parts) + '\n'
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if not os.path.exists(a.out) or open(a.out, encoding='utf-8').read() != text:
        open(a.out, 'w', encoding='utf-8', newline='\n').write(text)
    print(f'{a.out}: {len(text)} bytes')


if __name__ == '__main__':
    main()
