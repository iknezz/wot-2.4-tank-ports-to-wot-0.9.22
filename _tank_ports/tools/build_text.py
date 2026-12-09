import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mo
old = mo.read(sys.argv[1])
new = mo.read(sys.argv[2])
keys = ['Ch57_BZT_70', 'Ch57_BZT_70_descr', 'Ch57_BZT_70_short', 'Chassis_Ch57_BZT_70', 'Turret_1_Ch57_BZT_70', '_180_mm_ZPL_70_47', 'NORINCO_12150L_70_x2', 'A_220_70', '_180mm_Chuan_bei_572', '_180mm_Po_572', '_180mm_Sha_bao_28']
for k in keys:
    old[k] = new[k]
items = sorted((k.encode('utf8'), v.encode('utf8')) for k, v in old.items())
n = len(items)
o1 = 28
o2 = o1 + n * 8
pos = o2 + n * 8
kt = b''
vt = b''
blob = b''
for k, v in items:
    kt += struct.pack('<2I', len(k), pos + len(blob))
    blob += k + b'\0'
for k, v in items:
    vt += struct.pack('<2I', len(v), pos + len(blob))
    blob += v + b'\0'
os.makedirs(os.path.dirname(sys.argv[3]), exist_ok=True)
open(sys.argv[3], 'wb').write(struct.pack('<7I', 0x950412de, 0, n, o1, o2, 0, 0) + kt + vt + blob)
chk = mo.read(sys.argv[3])
print(n, chk['Ch57_BZT_70'], chk['Ch41_WZ_111_5A'], len(chk) == len(old))
