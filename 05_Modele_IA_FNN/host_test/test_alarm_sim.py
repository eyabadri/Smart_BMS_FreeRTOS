#!/usr/bin/env python3
import sys, time, serial

args = [a for a in sys.argv[1:] if not a.startswith("--")]
SLOW = "--slow" in sys.argv
port = args[0] if args else "COM9"
ser = serial.Serial(port, 115200, timeout=0.2)
buf = b""

def lines_for(seconds):
    global buf
    out, end = [], time.time() + seconds
    while time.time() < end:
        buf += ser.read(4096)
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            out.append(ln.decode(errors="replace").strip())
    return out

def last(lines, tag):
    for ln in reversed(lines):
        if ln.startswith(tag):
            return ln.split(",")
    return None

def state(lines):
    d, s = last(lines, "$DATA"), last(lines, "$STAT")
    if not d or not s:
        return None
    return {"V1": float(d[2]), "I1": float(d[3]), "mode": int(s[2]),
            "warn1": int(s[3]), "fault1": int(s[4]), "load1": int(s[5])}

def send(cmd, wait=1.5):
    ls = []
    if SLOW:
        for ch in (cmd + "\r\n").encode():
            ser.write(bytes([ch]))
            ls += lines_for(0.12)
    else:
        ser.write((cmd + "\r\n").encode())
    ls += lines_for(wait)
    acks = [l for l in ls if l.startswith("#")]
    st = state(ls)
    print(f"\n>>> {cmd}")
    for a in acks:
        print("    recu :", a)
    print("    etat :", st)
    return acks, st

ok = True
def check(cond, msg):
    global ok
    print(f"    [{'OK' if cond else 'ECHEC'}] {msg}")
    ok &= bool(cond)

st0 = state(lines_for(1.5))
print("Etat initial :", st0)
check(st0 is not None, "trames $DATA/$STAT recues")
check(st0 and st0["mode"] == 0, "mode SIMULATION")
check(st0 and st0["fault1"] == 0 and st0["load1"] == 1, "cellule 1 sans defaut, decharge autorisee")

a, st = send("FAULT UV 1")
check(any("#ACK,FAULT,UV,1" in x for x in a), "acquittement FAULT UV 1")
check(st and abs(st["V1"] - 2.90) < 0.01, "V1 = 2,90 V (injection)")
check(st and st["fault1"] & 1 and st["load1"] == 0, "fault1 = UV (bit 0), load1 = 0")
check(st and abs(st["I1"]) < 0.01, "I1 = 0 (operateur simule : cavalier retire)")
print("\n    >>> REGARDE LA CARTE : LD3 (orange, en haut du cercle) doit etre ALLUMEE FIXE pendant 8 s <<<")
st = state(lines_for(8.0))
check(st and st["fault1"] & 1, "defaut maintenu pendant l'observation de LD3")

a, st = send("FAULT NONE")
check(any("#ACK,FAULT,NONE,ALL" in x for x in a), "acquittement FAULT NONE")
check(st and st["V1"] > 3.5, "V1 revenue a ~4,1 V")
check(st and st["fault1"] & 1, "defaut toujours VERROUILLE")

a, st = send("CLEAR")
check(any(x.startswith("#ACK,CLEAR,0,0") for x in a), "acquittement CLEAR,0,0")
check(st and st["fault1"] == 0 and st["load1"] == 1, "defaut efface, decharge autorisee")
check(st and st["I1"] < -0.5, "courant revenu (~ -0,82 A)")

ser.close()
print("\nRESULTAT :", "TOUS LES TESTS REUSSIS" if ok else "AU MOINS UN ECHEC")
sys.exit(0 if ok else 1)
