import sys, zipfile, os, glob
out = sys.argv[1]
pat = sys.argv[2]
prefixes = sys.argv[3].split(';')
n = 0
for p in glob.glob(pat):
    z = zipfile.ZipFile(p)
    for i in z.infolist():
        if i.filename.endswith('/'):
            continue
        low = i.filename.lower()
        if any(low.startswith(x.lower()) for x in prefixes):
            dst = os.path.join(out, i.filename)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(z.read(i))
            n += 1
print(n)
