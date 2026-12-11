import zipfile, glob, sys, os
for p in glob.glob(sys.argv[1]):
    b = os.path.basename(p)
    if '_hd' in b or b[0].isdigit():
        continue
    z = zipfile.ZipFile(p)
    for n in z.namelist():
        if any(k in n.lower() for k in sys.argv[2].split(';')):
            print(b, n)
