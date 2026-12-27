"""Checks a Mac .zip made on Windows without needing a Mac:  python tools/release/check_mac_app.py <DorkDungeon-mac-x.zip> [version]
Both processor halves are there, the program is marked executable, and the ad-hoc code signature really matches every page of the
program, Info.plist and every sealed resource (Apple silicon refuses to start an app whose signature does not match).
It is not a substitute for opening the app on a real Mac."""
import hashlib, plistlib, struct, sys, zipfile

z = zipfile.ZipFile(sys.argv[1])
bad = z.testzip()
names = z.namelist()
app = names[0].split("/")[0]
fails = 0


def check(ok, what):
    global fails
    fails += not ok
    print(("PASS  " if ok else "FAIL  ") + what)


check(bad is None, "zip is whole")
plist_raw = z.read(app + "/Contents/Info.plist")
plist = plistlib.loads(plist_raw)
exe_name = app + "/Contents/MacOS/" + plist["CFBundleExecutable"]
mode = z.getinfo(exe_name).external_attr >> 16
check(bool(mode & 0o111), "program is executable (%o)" % mode)
print("      %s, version %s (%s)" % (plist["CFBundleIdentifier"], plist["CFBundleShortVersionString"], plist["CFBundleVersion"]))
if len(sys.argv) > 2:
    want = sys.argv[2].split("-")[0]
    check(plist["CFBundleShortVersionString"] == want and plist["CFBundleVersion"] == want, "Info.plist says " + want)

res_raw = z.read(app + "/Contents/_CodeSignature/CodeResources")
sealed = plistlib.loads(res_raw)["files2"]
for rel, v in sealed.items():
    h = v["hash2"] if isinstance(v, dict) else v
    p = app + "/Contents/" + rel
    check(p in names and hashlib.sha256(z.read(p)).digest() == h, "sealed file matches: " + rel)
for n in names:
    rel = n.removeprefix(app + "/Contents/")
    if not n.endswith("/") and rel.startswith("Resources/"):
        check(rel in sealed, "resource is sealed: " + rel)

exe = z.read(exe_name)
magic, count = struct.unpack(">II", exe[:8])
check(magic == 0xCAFEBABE, "universal program")
arches = set()
for i in range(count):
    cpu, _, off, size, _ = struct.unpack(">5I", exe[8 + i * 20:28 + i * 20])
    arch = {0x01000007: "x86_64", 0x0100000C: "arm64"}.get(cpu, hex(cpu))
    arches.add(arch)
    m = exe[off:off + size]
    ncmds = struct.unpack("<I", m[16:20])[0]
    pos, sig = 32, None
    for _ in range(ncmds):
        cmd, clen = struct.unpack("<II", m[pos:pos + 8])
        if cmd == 0x1D:
            sig = struct.unpack("<II", m[pos + 8:pos + 16])
        pos += clen
    if sig is None:
        check(False, arch + ": has a signature")
        continue
    blob = m[sig[0]:sig[0] + sig[1]]
    n = struct.unpack(">I", blob[8:12])[0]
    slots = [struct.unpack(">II", blob[12 + k * 8:20 + k * 8]) for k in range(n)]
    for kind, o in slots:
        if struct.unpack(">I", blob[o:o + 4])[0] != 0xFADE0C02:
            continue
        cd = blob[o:]
        _, _, _, flags, hoff, _, nspecial, ncode, limit = struct.unpack(">9I", cd[:36])
        hsize, htype, _, page = cd[36], cd[37], cd[38], 1 << cd[39]
        H = {1: hashlib.sha1, 2: hashlib.sha256}[htype]
        ok = all(H(m[k * page:min((k + 1) * page, limit)]).digest()[:hsize] == cd[hoff + k * hsize:hoff + (k + 1) * hsize] for k in range(ncode))
        check(ok and limit == sig[0], "%s: all %d program pages match the %s signature (ad-hoc: %s)" % (arch, ncode, H().name, bool(flags & 2)))
        for slot, raw, what in ((1, plist_raw, "Info.plist"), (3, res_raw, "CodeResources")):
            got = cd[hoff - slot * hsize:hoff - (slot - 1) * hsize]
            check(nspecial >= slot and got == H(raw).digest()[:hsize], "%s: signature covers %s (%s)" % (arch, what, H().name))
check(arches == {"x86_64", "arm64"}, "runs on Apple silicon and Intel: " + ", ".join(sorted(arches)))
print("MAC APP CHECK " + ("PASSED" if not fails else "FAILED: %d" % fails))
sys.exit(1 if fails else 0)
