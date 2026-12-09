import glob
import os
import shutil
import struct
import subprocess
import sys
import zipfile

import numpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
NATION = 'italy'
TEMPLATE = 'poland'
SOURCE_CLIENT = r'D:\World_of_Tanks_EU'
LANGUAGE = 'italian'
MODE = 'IT'
PRESET = 'NationalDefault'
BANK = 'voiceover.bnk'
LANGUAGE_KEY = 0xD10C0503
RATE = 24000
VORBIS = 0x00040001
ADPCM = 0x00020001
OPUS = 0x00140001
ALIGN = 16
BLOCK = 36
BLOCK_SAMPLES = 65
FFMPEG_GLOB = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Microsoft', 'WinGet', 'Packages', 'Gyan.FFmpeg*', '*',
                           'bin', 'ffmpeg.exe')
STEPS = numpy.array([7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80,
                     88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544,
                     598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749,
                     3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635,
                     13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767], dtype=numpy.int64)
INDEX = numpy.array([-1, -1, -1, -1, 2, 4, 6, 8, -1, -1, -1, -1, 2, 4, 6, 8], dtype=numpy.int64)
NIBBLES = numpy.arange(16, dtype=numpy.int64)
START_SPREAD = numpy.array([-6, -3, 0, 3, 6], dtype=numpy.int64)
LOOKAHEAD = 2


def fnv1(text):
    value = 2166136261
    for byte in text.lower().encode():
        value = (value * 16777619) & 0xffffffff
        value ^= byte
    return value


def package_member(patterns, rel):
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            try:
                archive = zipfile.ZipFile(path)
            except zipfile.BadZipFile:
                continue
            with archive:
                for name in archive.namelist():
                    if name.lower() == rel.lower():
                        return archive.read(name), path
    raise SystemExit('%s is in none of %s' % (rel, ', '.join(patterns)))


def chunks(data, start=0):
    offset = start
    while offset + 8 <= len(data):
        tag, size = struct.unpack_from('<4sI', data, offset)
        yield tag, offset + 8, size
        offset += 8 + size


def riff_chunks(blob):
    offset = 12
    while offset + 8 <= len(blob):
        tag, size = struct.unpack_from('<4sI', blob, offset)
        yield tag, offset + 8, size
        offset += 8 + size + (size & 1)


class Bank(object):
    def __init__(self, data):
        self.data = data
        self.parts = []
        self.media = {}
        self.sounds = {}
        self.hirc = None
        for tag, start, size in chunks(data):
            self.parts.append((tag, start, size))
            if tag == b'DIDX':
                for offset in range(start, start + size, 12):
                    media_id, where, length = struct.unpack_from('<III', data, offset)
                    self.media[media_id] = (where, length)
            elif tag == b'DATA':
                self.data_start = start
            elif tag == b'HIRC':
                self.hirc = (start, size)
                count = struct.unpack_from('<I', data, start)[0]
                offset = start + 4
                for _ in range(count):
                    kind, length = struct.unpack_from('<BI', data, offset)
                    object_id = struct.unpack_from('<I', data, offset + 5)[0]
                    if kind == 2:
                        self.sounds[object_id] = offset + 9
                    offset += 5 + length
                if offset != start + size:
                    raise SystemExit('HIRC objects do not fill the chunk')

    def header(self):
        tag, start, size = self.parts[0]
        if tag != b'BKHD':
            raise SystemExit('the bank does not start with BKHD')
        return self.data[start:start + size]

    def sound(self, sound_id):
        return struct.unpack_from('<IBII', self.data, self.sounds[sound_id])

    def blob(self, media_id):
        where, length = self.media[media_id]
        return self.data[self.data_start + where:self.data_start + where + length]


def fmt_of(blob):
    if blob[:4] != b'RIFF' or blob[8:12] != b'WAVE':
        raise SystemExit('a media file is not RIFF WAVE')
    for tag, start, size in riff_chunks(blob):
        if tag == b'fmt ':
            return blob[start:start + size]
    raise SystemExit('a media file has no fmt chunk')


def vorbis_media(blob):
    fmt = fmt_of(blob)
    if struct.unpack_from('<H', fmt)[0] != 0xFFFF or len(fmt) != 66:
        raise SystemExit('a Vorbis media file has an unexpected fmt chunk')
    body = b''
    for tag, start, size in riff_chunks(blob):
        if tag == b'hash':
            continue
        body += struct.pack('<4sI', tag, size) + blob[start:start + size] + (b'\0' if size & 1 else b'')
    return b'RIFF' + struct.pack('<I', len(body) + 4) + b'WAVE' + body


def ogg_crc_table():
    table = []
    for value in range(256):
        crc = value << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xffffffff if crc & 0x80000000 else (crc << 1) & 0xffffffff
        table.append(crc)
    return table


CRC_TABLE = ogg_crc_table()


def ogg_crc(data):
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xffffffff) ^ CRC_TABLE[((crc >> 24) & 0xff) ^ byte]
    return crc


def ogg_page(packet, granule, sequence, flags):
    lacing = bytearray()
    size = len(packet)
    while size >= 255:
        lacing.append(255)
        size -= 255
    lacing.append(size)
    page = bytearray(struct.pack('<4sBBqIIIB', b'OggS', 0, flags, granule, 1, sequence, 0, len(lacing)) + bytes(lacing)
                     + packet)
    struct.pack_into('<I', page, 22, ogg_crc(page))
    return bytes(page)


def opus_pcm(blob, ffmpeg):
    parts = dict((tag, blob[start:start + size]) for tag, start, size in riff_chunks(blob))
    fmt, seek, data = parts[b'fmt '], parts.get(b'seek'), parts[b'data']
    if struct.unpack_from('<H', fmt)[0] != 0x3041 or seek is None:
        raise SystemExit('an Opus media file has an unexpected layout')
    channels = struct.unpack_from('<H', fmt, 2)[0]
    frame, layout, total, count, skip = struct.unpack_from('<HIIIH', fmt, 18)
    sizes = struct.unpack('<%dH' % count, seek[:count * 2])
    if sum(sizes) != len(data):
        raise SystemExit('an Opus seek table does not add up to its data')
    head = struct.pack('<8sBBHIhB', b'OpusHead', 1, channels, skip, 48000, 0, 0)
    tags = struct.pack('<8sI', b'OpusTags', 4) + b'wwem' + struct.pack('<I', 0)
    pages = [ogg_page(head, 0, 0, 2), ogg_page(tags, 0, 1, 0)]
    offset = 0
    granule = 0
    for number, size in enumerate(sizes):
        granule += frame
        last = number == len(sizes) - 1
        pages.append(ogg_page(data[offset:offset + size], min(granule, total + skip) if last else granule, number + 2,
                              4 if last else 0))
        offset += size
    raw = subprocess.run([ffmpeg, '-v', 'error', '-f', 'ogg', '-i', 'pipe:0', '-ac', '1', '-ar', str(RATE), '-f', 'f32le',
                          'pipe:1'], input=b''.join(pages), capture_output=True, check=True).stdout
    pcm = numpy.frombuffer(raw, dtype='<f4').astype(numpy.float64)
    peak = float(numpy.abs(pcm).max()) if len(pcm) else 0.0
    gain = 0.999 / peak if peak > 0.999 else 1.0
    return numpy.round(pcm * gain * 32767).astype(numpy.int64), gain


def apply(hist, index, nibble):
    step = STEPS[index]
    delta = (step >> 3) + (nibble & 1) * (step >> 2) + ((nibble >> 1) & 1) * (step >> 1) + ((nibble >> 2) & 1) * step
    delta = numpy.where(nibble & 8, -delta, delta)
    return numpy.clip(hist + delta, -32768, 32767), numpy.clip(index + INDEX[nibble], 0, 88)


def greedy(hist, index, target):
    step = STEPS[index]
    diff = target - hist
    nibble = numpy.where(diff < 0, 8, 0)
    diff = numpy.abs(diff)
    for bit, part in ((4, step), (2, step >> 1), (1, step >> 2)):
        take = diff >= part
        nibble = nibble | numpy.where(take, bit, 0)
        diff = numpy.where(take, diff - part, diff)
    return nibble


def encode_blocks(blocks):
    count = blocks.shape[0]
    first = numpy.abs(numpy.diff(blocks[:, :9], axis=1)).mean(axis=1)
    guess = numpy.searchsorted(STEPS, numpy.maximum(first * 1.2, 7)).clip(0, 88)
    starts = numpy.clip(guess[:, None] + START_SPREAD[None, :], 0, 88)
    hist = numpy.repeat(blocks[:, :1], starts.shape[1], axis=1)
    index = starts.copy()
    nibbles = numpy.zeros((count, starts.shape[1], BLOCK_SAMPLES - 1), dtype=numpy.int64)
    error = numpy.zeros((count, starts.shape[1]), dtype=numpy.float64)
    for t in range(1, BLOCK_SAMPLES):
        h1, i1 = apply(hist[:, :, None], index[:, :, None], NIBBLES[None, None, :])
        cost = ((blocks[:, t][:, None, None] - h1) ** 2).astype(numpy.float64)
        h, i = h1, i1
        for ahead in range(1, LOOKAHEAD + 1):
            if t + ahead >= BLOCK_SAMPLES:
                break
            future = blocks[:, t + ahead][:, None, None]
            h, i = apply(h, i, greedy(h, i, future))
            cost += ((future - h) ** 2).astype(numpy.float64)
        best = numpy.argmin(cost, axis=2)
        nibbles[:, :, t - 1] = best
        hist = numpy.take_along_axis(h1, best[:, :, None], axis=2)[:, :, 0]
        index = numpy.take_along_axis(i1, best[:, :, None], axis=2)[:, :, 0]
        error += (blocks[:, t][:, None] - hist) ** 2
    pick = numpy.argmin(error, axis=1)
    rows = numpy.arange(count)
    return starts[rows, pick], nibbles[rows, pick]


def adpcm_encode(samples):
    count = max(1, (len(samples) + BLOCK_SAMPLES - 1) // BLOCK_SAMPLES)
    padded = numpy.zeros(count * BLOCK_SAMPLES, dtype=numpy.int64)
    padded[:len(samples)] = samples
    blocks = padded.reshape(count, BLOCK_SAMPLES)
    starts, nibbles = encode_blocks(blocks)
    out = numpy.zeros((count, BLOCK), dtype=numpy.uint8)
    out[:, 0:2] = blocks[:, 0].astype('<i2').view(numpy.uint8).reshape(count, 2)
    out[:, 2] = starts
    out[:, 4:] = (nibbles[:, 0::2] | (nibbles[:, 1::2] << 4)).astype(numpy.uint8)
    return out.tobytes()


def adpcm_decode(data):
    blocks = numpy.frombuffer(data, dtype=numpy.uint8).reshape(-1, BLOCK)
    hist = blocks[:, 0:2].copy().view('<i2')[:, 0].astype(numpy.int64)
    index = blocks[:, 2].astype(numpy.int64).clip(0, 88)
    raw = blocks[:, 4:].astype(numpy.int64)
    nibbles = numpy.empty((blocks.shape[0], BLOCK_SAMPLES - 1), dtype=numpy.int64)
    nibbles[:, 0::2] = raw & 15
    nibbles[:, 1::2] = raw >> 4
    out = numpy.empty((blocks.shape[0], BLOCK_SAMPLES), dtype=numpy.int64)
    out[:, 0] = hist
    for t in range(BLOCK_SAMPLES - 1):
        hist, index = apply(hist, index, nibbles[:, t])
        out[:, t + 1] = hist
    return out.reshape(-1)


def adpcm_media(samples):
    data = adpcm_encode(samples)
    fmt = struct.pack('<HHIIHHHHI', 2, 1, RATE, RATE * BLOCK // (BLOCK_SAMPLES - 1), BLOCK, 4, 6, 0, 0x4101)
    body = struct.pack('<4sI', b'fmt ', len(fmt)) + fmt + struct.pack('<4sI', b'JUNK', 4) + b'\0' * 4
    body += struct.pack('<4sI', b'data', len(data)) + data
    return b'RIFF' + struct.pack('<I', len(body) + 4) + b'WAVE' + body, data


def snr(reference, data):
    back = adpcm_decode(data)[:len(reference)]
    noise = float(((reference - back) ** 2).sum())
    power = float((reference.astype(numpy.float64) ** 2).sum())
    return 10 * numpy.log10(power / noise) if noise and power else 99.0


def stock_media_ids(patterns):
    ids = set()
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if not name.lower().endswith('.bnk'):
                        continue
                    with archive.open(name) as handle:
                        head = handle.read(4096)
                    for tag, start, size in chunks(head):
                        if tag == b'DIDX':
                            with archive.open(name) as handle:
                                table = handle.read(start + size)[start:]
                            ids.update(struct.unpack_from('<I', table, offset)[0] for offset in range(0, size, 12))
                            break
                        if start + size > len(head):
                            break
    return ids


def find_ffmpeg():
    found = shutil.which('ffmpeg') or next(iter(sorted(glob.glob(FFMPEG_GLOB))), None)
    if not found:
        raise SystemExit('ffmpeg is needed to decode the Opus lines; install it (winget install Gyan.FFmpeg)')
    return found


def build(template, source, ffmpeg, taken):
    data = bytearray(template.data)
    media = {}
    origin = {}
    report = {'vorbis': 0, 'converted': 0, 'silent': 0, 'renamed': 0, 'snr': [], 'gain': 0}
    silent, _ = adpcm_media(numpy.zeros(BLOCK_SAMPLES, dtype=numpy.int64))
    converted = {}
    for sound_id in sorted(template.sounds):
        plugin, stream, media_id, size = template.sound(sound_id)
        if stream != 0 or media_id not in template.media or template.media[media_id][1] != size:
            raise SystemExit('template sound %d is not an embedded media file of its listed size' % sound_id)
        if sound_id in source.sounds:
            source_plugin, source_stream, source_media, source_size = source.sound(sound_id)
            if source_stream != 0 or source_media not in source.media:
                raise SystemExit('source sound %d is not embedded' % sound_id)
            key = source_media
            if key not in converted:
                blob = source.blob(source_media)
                if source_plugin == VORBIS:
                    converted[key] = (vorbis_media(blob), VORBIS)
                    report['vorbis'] += 1
                elif source_plugin == OPUS:
                    pcm, gain = opus_pcm(blob, ffmpeg)
                    wem, raw = adpcm_media(pcm)
                    converted[key] = (wem, ADPCM)
                    report['converted'] += 1
                    report['snr'].append(snr(pcm, raw))
                    report['gain'] += gain < 1.0
                else:
                    raise SystemExit('source sound %d uses codec plugin %#x' % (sound_id, source_plugin))
            wem, new_plugin = converted[key]
        else:
            key = None
            wem, new_plugin = silent, ADPCM
            report['silent'] += 1
        target_id = media_id
        if target_id in origin and origin[target_id] != key:
            target_id = fnv1('%s/%d' % (NATION, sound_id))
            while target_id in taken or target_id in origin:
                target_id = (target_id + 1) & 0xffffffff
            report['renamed'] += 1
        origin[target_id] = key
        media[target_id] = wem
        struct.pack_into('<IBII', data, template.sounds[sound_id], new_plugin, 0, target_id, len(wem))
    header = bytearray(template.header())
    struct.pack_into('<I', header, 8, fnv1(LANGUAGE) ^ LANGUAGE_KEY)
    index = bytearray()
    blob = bytearray()
    for media_id in sorted(media):
        while len(blob) % ALIGN:
            blob.append(0)
        index += struct.pack('<III', media_id, len(blob), len(media[media_id]))
        blob += media[media_id]
    hirc_start, hirc_size = template.hirc
    out = bytearray()
    for tag, start, size in template.parts:
        if tag == b'BKHD':
            body = bytes(header)
        elif tag == b'DIDX':
            body = bytes(index)
        elif tag == b'DATA':
            body = bytes(blob)
        elif tag == b'HIRC':
            body = bytes(data[hirc_start:hirc_start + hirc_size])
        else:
            body = template.data[start:start + size]
        out += struct.pack('<4sI', tag, len(body)) + body
    return bytes(out), report


def check(bank_bytes, template):
    bank = Bank(bank_bytes)
    if set(bank.sounds) != set(template.sounds):
        raise SystemExit('the new bank lost or gained sound objects')
    ids = [struct.unpack_from('<I', bank_bytes, offset)[0] for tag, start, size in bank.parts if tag == b'DIDX'
           for offset in range(start, start + size, 12)]
    if ids != sorted(ids):
        raise SystemExit('the media index is not sorted')
    codecs = {}
    for sound_id in bank.sounds:
        plugin, stream, media_id, size = bank.sound(sound_id)
        where, length = bank.media[media_id]
        if length != size or where % ALIGN:
            raise SystemExit('sound %d does not match its media entry' % sound_id)
        codec = struct.unpack_from('<H', fmt_of(bank.blob(media_id)))[0]
        if (plugin, codec) not in ((VORBIS, 0xFFFF), (ADPCM, 0x0002)):
            raise SystemExit('sound %d: plugin %#x with codec %#x' % (sound_id, plugin, codec))
        codecs[plugin] = codecs.get(plugin, 0) + 1
    template_rest = template.data[template.hirc[0]:template.hirc[0] + template.hirc[1]]
    new_rest = bank_bytes[bank.hirc[0]:bank.hirc[0] + bank.hirc[1]]
    changed = sum(1 for a, b in zip(template_rest, new_rest) if a != b)
    if len(template_rest) != len(new_rest):
        raise SystemExit('the object hierarchy changed size')
    return codecs, changed, len(bank.media)


def sound_modes():
    mode = bwxml.Node('mode', children=[
        bwxml.Node('name', MODE), bwxml.Node('wwise_language', NATION), bwxml.Node('description', ''),
        bwxml.Node('invisible', 'True'),
        bwxml.Node('wwbanks', children=[bwxml.Node('bank', '%s\\%s' % (NATION, BANK))])])
    preset = bwxml.Node('preset', children=[
        bwxml.Node('name', PRESET),
        bwxml.Node('nations', children=[bwxml.Node('nation', children=[bwxml.Node('name', NATION),
                                                                       bwxml.Node('soundMode', MODE)])])])
    return bwxml.Node('root', children=[bwxml.Node('modes', children=[mode]),
                                        bwxml.Node('nationalPresetsOverrides', children=[preset])])


def write(rel, data):
    path = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as handle:
        handle.write(data)
    return path


def run(ffmpeg=None):
    ffmpeg = ffmpeg or find_ffmpeg()
    stock = [os.path.join(GAME, 'res', 'packages', 'audioww*.pkg')]
    template_data, template_path = package_member(stock, 'audioww/%s/%s' % (TEMPLATE, BANK))
    source_data, source_path = package_member([os.path.join(SOURCE_CLIENT, 'res', 'packages', 'audioww*.pkg')],
                                              'audioww/%s/%s' % (NATION, BANK))
    template = Bank(template_data)
    source = Bank(source_data)
    common = set(template.sounds) & set(source.sounds)
    print('template %s in %s: %d sounds; source %s: %d sounds, %d shared' % (
        TEMPLATE, os.path.basename(template_path), len(template.sounds), os.path.basename(source_path),
        len(source.sounds), len(common)))
    bank_bytes, report = build(template, source, ffmpeg, stock_media_ids(stock))
    codecs, changed, media_count = check(bank_bytes, template)
    rel_bank = 'audioww/%s/%s' % (NATION, BANK)
    write(rel_bank, bank_bytes)
    rel_modes = 'gui/soundModes/%s_sound_modes.xml' % NATION
    modes_path = os.path.join(PAYLOAD, *rel_modes.split('/'))
    os.makedirs(os.path.dirname(modes_path), exist_ok=True)
    bwxml.save(modes_path, sound_modes(), os.path.basename(rel_modes))
    scores = sorted(report['snr'])
    print('lines: %d Vorbis copied, %d Opus converted to IMA ADPCM %d Hz (signal to noise %.1f dB lowest, %.1f dB median;'
          ' %d scaled down to avoid clipping), %d with no %s recording left silent, %d media ids split' % (
              report['vorbis'], report['converted'], RATE, scores[0] if scores else 0,
              scores[len(scores) // 2] if scores else 0, report['gain'], report['silent'], NATION, report['renamed']))
    print('bank: %d bytes, %d media files, %d Vorbis and %d ADPCM sounds, %d hierarchy bytes changed, language %s' % (
        len(bank_bytes), media_count, codecs.get(VORBIS, 0), codecs.get(ADPCM, 0), changed, LANGUAGE))
    print('sound mode %s: wwise_language %s, %s preset maps %s to it' % (MODE, NATION, PRESET, NATION))
    return [rel_bank, rel_modes]


def main(argv):
    written = run(argv[1] if len(argv) > 1 else None)
    listing = os.path.join(PORTS, 'nations', NATION + '.txt')
    rows = set()
    if os.path.isfile(listing):
        with open(listing, encoding='utf-8') as handle:
            rows = set(line.strip() for line in handle if line.strip())
    rows.update(written)
    with open(listing, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(sorted(rows, key=str.lower)) + '\n')
    print('listed in %s' % os.path.relpath(listing, PORTS))


if __name__ == '__main__':
    main(sys.argv)
