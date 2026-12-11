import io
import os
import struct
import sys

import numpy as np
from PIL import Image

BC7_FORMATS = (97, 98, 99)
HEADER = 128
DX10_HEADER = 20


def header_info(data):
    if data[:4] != b'DDS ' or len(data) < HEADER:
        return None
    height, width = struct.unpack('<2I', data[12:20])
    mips = max(1, struct.unpack('<I', data[28:32])[0])
    fourcc = data[84:88]
    info = {'width': width, 'height': height, 'mips': mips, 'fourcc': fourcc, 'dxgi': None, 'array': 1}
    if fourcc == b'DX10' and len(data) >= HEADER + DX10_HEADER:
        dxgi, dimension, misc, array = struct.unpack('<4I', data[HEADER:HEADER + 16])
        info.update(dxgi=dxgi, array=array, dimension=dimension, misc=misc)
    return info


def is_bc7(data):
    info = header_info(data)
    return info is not None and info['dxgi'] in BC7_FORMATS


def level_sizes(width, height, mips):
    sizes = []
    for level in range(mips):
        w = max(1, width >> level)
        h = max(1, height >> level)
        sizes.append((w, h, max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16))
    return sizes


def decode_level(head, w, h, blob):
    level_head = bytearray(head)
    struct.pack_into('<2I', level_head, 12, h, w)
    struct.pack_into('<I', level_head, 20, len(blob))
    struct.pack_into('<I', level_head, 28, 1)
    image = Image.open(io.BytesIO(bytes(level_head) + blob))
    image.load()
    return np.asarray(image.convert('RGBA'), dtype=np.uint8)


def blocks_of(rgba):
    h, w = rgba.shape[:2]
    ph, pw = max(4, (h + 3) // 4 * 4), max(4, (w + 3) // 4 * 4)
    padded = np.pad(rgba, ((0, ph - h), (0, pw - w), (0, 0)), mode='edge')
    rows, cols = ph // 4, pw // 4
    return padded.reshape(rows, 4, cols, 4, 4).transpose(0, 2, 1, 3, 4).reshape(rows * cols, 16, 4)


def quantize565(colors):
    c = np.clip(np.rint(colors), 0, 255).astype(np.int32)
    r = (c[..., 0] * 31 + 127) // 255
    g = (c[..., 1] * 63 + 127) // 255
    b = (c[..., 2] * 31 + 127) // 255
    return (r << 11) | (g << 5) | b


def expand565(value):
    r = (value >> 11) & 31
    g = (value >> 5) & 63
    b = value & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], axis=-1).astype(np.float64)


def color_palette(c0, c1):
    e0, e1 = expand565(c0), expand565(c1)
    return np.stack([e0, e1, (2 * e0 + e1) / 3.0, (e0 + 2 * e1) / 3.0], axis=1)


def color_indices(pixels, c0, c1):
    palette = color_palette(c0, c1)
    distance = ((pixels[:, :, None, :] - palette[:, None, :, :]) ** 2).sum(-1)
    return distance.argmin(-1), distance.min(-1).sum(-1)


def principal_endpoints(pixels):
    mean = pixels.mean(1)
    centred = pixels - mean[:, None, :]
    cov = np.einsum('npi,npj->nij', centred, centred)
    axis = np.ones((len(pixels), 3)) / np.sqrt(3.0)
    for _ in range(8):
        axis = np.einsum('nij,nj->ni', cov, axis)
        norm = np.linalg.norm(axis, axis=1, keepdims=True)
        axis = np.where(norm > 1e-9, axis / np.maximum(norm, 1e-9), np.ones_like(axis) / np.sqrt(3.0))
    t = np.einsum('npi,ni->np', centred, axis)
    return mean + axis * t.max(1, keepdims=True), mean + axis * t.min(1, keepdims=True)


def refine(pixels, indices):
    weights = np.array([1.0, 0.0, 2.0 / 3.0, 1.0 / 3.0])[indices]
    a = weights
    b = 1.0 - weights
    aa = (a * a).sum(1)
    bb = (b * b).sum(1)
    ab = (a * b).sum(1)
    ax = np.einsum('np,npc->nc', a, pixels)
    bx = np.einsum('np,npc->nc', b, pixels)
    det = aa * bb - ab * ab
    ok = np.abs(det) > 1e-9
    safe = np.where(ok, det, 1.0)
    e0 = (ax * bb[:, None] - bx * ab[:, None]) / safe[:, None]
    e1 = (bx * aa[:, None] - ax * ab[:, None]) / safe[:, None]
    return e0, e1, ok


def encode_colors(pixels):
    high, low = principal_endpoints(pixels)
    c0, c1 = quantize565(high), quantize565(low)
    indices, error = color_indices(pixels, c0, c1)
    for _ in range(2):
        e0, e1, ok = refine(pixels, indices)
        n0, n1 = quantize565(e0), quantize565(e1)
        n0, n1 = np.where(ok, n0, c0), np.where(ok, n1, c1)
        new_indices, new_error = color_indices(pixels, n0, n1)
        better = new_error < error
        c0, c1 = np.where(better, n0, c0), np.where(better, n1, c1)
        indices = np.where(better[:, None], new_indices, indices)
        error = np.where(better, new_error, error)
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    indices = np.where(swap[:, None], np.array([1, 0, 3, 2])[indices], indices)
    equal = c0 == c1
    indices = np.where(equal[:, None], 0, indices)
    bits = (indices.astype(np.uint64) << (2 * np.arange(16, dtype=np.uint64))).sum(1)
    out = np.zeros((len(pixels), 8), dtype=np.uint8)
    out[:, 0:2] = c0.astype('<u2').view(np.uint8).reshape(-1, 2)
    out[:, 2:4] = c1.astype('<u2').view(np.uint8).reshape(-1, 2)
    out[:, 4:8] = bits.astype('<u4').view(np.uint8).reshape(-1, 4)
    return out


def encode_alpha(alpha):
    a0 = alpha.max(1).astype(np.int32)
    a1 = alpha.min(1).astype(np.int32)
    steps = np.arange(8)
    weights0 = np.array([7, 0, 6, 5, 4, 3, 2, 1])
    weights1 = 7 - weights0
    palette = (weights0[None, :] * a0[:, None] + weights1[None, :] * a1[:, None]) // 7
    palette[:, 0], palette[:, 1] = a0, a1
    distance = np.abs(alpha[:, :, None].astype(np.int32) - palette[:, None, :])
    indices = steps[distance.argmin(-1)]
    indices = np.where((a0 == a1)[:, None], 0, indices)
    bits = (indices.astype(np.uint64) << (3 * np.arange(16, dtype=np.uint64))).sum(1)
    out = np.zeros((len(alpha), 8), dtype=np.uint8)
    out[:, 0] = a0
    out[:, 1] = a1
    out[:, 2:8] = bits.astype('<u8').view(np.uint8).reshape(-1, 8)[:, :6]
    return out


def encode_bc3(rgba):
    blocks = blocks_of(rgba)
    out = np.concatenate([encode_alpha(blocks[:, :, 3]), encode_colors(blocks[:, :, :3].astype(np.float64))], axis=1)
    return out.tobytes()


def convert(data):
    info = header_info(data)
    if info is None or info['dxgi'] not in BC7_FORMATS:
        raise ValueError('not a BC7 texture')
    if info['array'] != 1 or info.get('dimension') != 3 or info.get('misc', 0) & 4:
        raise ValueError('a BC7 texture array or cube map, which 0.9.22 cannot use')
    head = data[:HEADER + DX10_HEADER]
    offset = HEADER + DX10_HEADER
    levels = []
    errors = []
    for w, h, size in level_sizes(info['width'], info['height'], info['mips']):
        rgba = decode_level(head, w, h, data[offset:offset + size])
        offset += size
        encoded = encode_bc3(rgba)
        levels.append(encoded)
        errors.append(round_trip_error(rgba, encoded, w, h))
    legacy = bytearray(data[:HEADER])
    struct.pack_into('<I', legacy, 80, 4)
    legacy[84:88] = b'DXT5'
    struct.pack_into('<5I', legacy, 88, 0, 0, 0, 0, 0)
    return bytes(legacy) + b''.join(levels), errors


def round_trip_error(rgba, encoded, w, h):
    head = bytearray(HEADER)
    head[0:4] = b'DDS '
    struct.pack_into('<7I', head, 4, 124, 0x81007, h, w, len(encoded), 0, 1)
    struct.pack_into('<2I', head, 76, 32, 4)
    head[84:88] = b'DXT5'
    struct.pack_into('<I', head, 108, 0x1000)
    image = Image.open(io.BytesIO(bytes(head) + encoded))
    image.load()
    back = np.asarray(image.convert('RGBA'), dtype=np.int16)
    return float(np.abs(back - rgba.astype(np.int16)).mean())


def main(argv):
    if len(argv) < 2:
        raise SystemExit('usage: dds_convert.py <folder or file> [...]')
    changed = 0
    for target in argv[1:]:
        paths = [target] if os.path.isfile(target) else [
            os.path.join(folder, name) for folder, dirs, files in os.walk(target) for name in files if name.lower().endswith('.dds')]
        for path in sorted(paths):
            with open(path, 'rb') as handle:
                data = handle.read()
            if not is_bc7(data):
                continue
            try:
                out, errors = convert(data)
            except ValueError as error:
                print('%s: left as it is, %s' % (path, error))
                continue
            with open(path, 'wb') as handle:
                handle.write(out)
            changed += 1
            print('%s: BC7 -> DXT5, %d mip level(s), mean error %.2f on the top level' % (path, len(errors), errors[0]))
    print('%d texture(s) converted' % changed)


if __name__ == '__main__':
    main(sys.argv)
