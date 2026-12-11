import io
import os
import re
import sys
import zipfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
CONTOURS = os.path.join(PAYLOAD, 'gui', 'maps', 'icons', 'vehicle', 'contour')
TARGET = os.path.join(PAYLOAD, 'gui', 'flash', 'atlases')
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
ATLASES = ('battleAtlas', 'vehicleMarkerAtlas')
PADDING = 1
ENTRY = re.compile(r'<SubTexture>\s*<name>\s*([^<]+?)\s*</name>\s*<x>\s*(\d+)\s*</x>\s*<y>\s*(\d+)\s*</y>'
                   r'\s*<width>\s*(\d+)\s*</width>\s*<height>\s*(\d+)\s*</height>\s*</SubTexture>')


def entries(xml):
    return [(name, int(x), int(y), int(w), int(h)) for name, x, y, w, h in ENTRY.findall(xml)]


def trimmed(path):
    image = Image.open(path).convert('RGBA')
    box = image.getchannel('A').getbbox()
    if box is None:
        raise SystemExit('%s is fully transparent' % path)
    return image.crop((box[0], 0, box[2], image.size[1]))


def ported_icons():
    if not os.path.isdir(CONTOURS):
        return []
    icons = []
    for file_name in sorted(os.listdir(CONTOURS)):
        if file_name.lower().endswith('.png'):
            icons.append((file_name[:-4], trimmed(os.path.join(CONTOURS, file_name))))
    return icons


def _overlaps(rect, rects):
    x, y, w, h = rect
    for other_x, other_y, other_w, other_h in rects:
        if (x < other_x + other_w + PADDING and other_x < x + w + PADDING and
                y < other_y + other_h + PADDING and other_y < y + h + PADDING):
            return True
    return False


def _transparent(atlas, rect):
    x, y, w, h = rect
    return atlas.crop((x, y, x + w, y + h)).getchannel('A').getbbox() is None


def place(atlas, rects, size):
    width, height = size
    candidates = set([(0, 0)])
    for x, y, w, h in rects:
        candidates.add((x + w + PADDING, y))
        candidates.add((x, y + h + PADDING))
    for x, y in sorted(candidates, key=lambda point: (point[1], point[0])):
        rect = (x, y, width, height)
        if x + width > atlas.size[0] or y + height > atlas.size[1]:
            continue
        if not _overlaps(rect, rects) and _transparent(atlas, rect):
            return atlas, rect
    top = atlas.size[1] + PADDING
    grown = Image.new('RGBA', (atlas.size[0], top + height), (0, 0, 0, 0))
    grown.paste(atlas, (0, 0))
    return grown, (0, top, width, height)


def subtexture(name, rect, newline):
    lines = ('\t<SubTexture>', '\t\t<name> %s </name>' % name, '\t\t<x> %d </x>' % rect[0],
             '\t\t<y> %d </y>' % rect[1], '\t\t<width> %d </width>' % rect[2],
             '\t\t<height> %d </height>' % rect[3], '\t</SubTexture>')
    return newline.join(lines) + newline


def build(package, atlas_name, icons):
    atlas = Image.open(io.BytesIO(package.read('gui/flash/atlases/%s.png' % atlas_name))).convert('RGBA')
    xml = package.read('gui/flash/atlases/%s.xml' % atlas_name).decode('utf-8')
    known = entries(xml)
    newline = '\r\n' if '\r\n' in xml else '\n'
    names = set(entry[0] for entry in known)
    rects = [entry[1:] for entry in known]
    added = []
    for name, image in icons:
        if name in names:
            continue
        atlas, rect = place(atlas, rects, image.size)
        atlas.paste(image, rect[:2])
        rects.append(rect)
        added.append(subtexture(name, rect, newline))
        names.add(name)
    if not added:
        return 0, atlas.size
    closing = xml.rindex('</root>')
    xml = xml[:closing] + ''.join(added) + xml[closing:]
    os.makedirs(TARGET, exist_ok=True)
    atlas.save(os.path.join(TARGET, atlas_name + '.png'), optimize=True)
    with open(os.path.join(TARGET, atlas_name + '.xml'), 'w', encoding='utf-8', newline='') as handle:
        handle.write(xml)
    return len(added), atlas.size


def main(argv):
    icons = ported_icons()
    for atlas_name in ATLASES:
        for extension in ('.png', '.xml'):
            path = os.path.join(TARGET, atlas_name + extension)
            if os.path.exists(path):
                os.remove(path)
    if os.path.isdir(TARGET) and not os.listdir(TARGET):
        os.rmdir(TARGET)
    with zipfile.ZipFile(GUI_PACKAGE) as package:
        for atlas_name in ATLASES:
            count, size = build(package, atlas_name, icons)
            print('%s: %d ported icon(s) added (%dx%d)' % (atlas_name, count, size[0], size[1]))


if __name__ == '__main__':
    main(sys.argv)
