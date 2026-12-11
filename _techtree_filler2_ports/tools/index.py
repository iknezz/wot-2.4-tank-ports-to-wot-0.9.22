import zipfile, glob, os, pickle, sys
idx = {}
for p in glob.glob(sys.argv[1] + '/*.pkg'):
    try:
        z = zipfile.ZipFile(p)
    except Exception as e:
        print('bad', p, e)
        continue
    for i in z.infolist():
        if not i.filename.endswith('/'):
            idx[i.filename.lower()] = (os.path.basename(p), i.filename, i.file_size)
pickle.dump(idx, open(sys.argv[2], 'wb'))
print(len(idx))
