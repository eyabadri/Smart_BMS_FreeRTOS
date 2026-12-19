#!/usr/bin/env python3
import pathlib
import re
import subprocess
import sys
import time

CLI = r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
NM = (r"C:\ST\STM32CubeIDE_1.17.0\STM32CubeIDE\plugins\com.st.stm32cube.ide.mcu.externaltools."
      r"gnu-tools-for-stm32.12.3.rel1.win32_1.1.0.202410251130\tools\bin\arm-none-eabi-nm.exe")
ELF = str(pathlib.Path(__file__).resolve().parent.parent / "01_Firmware_STM32" / "binaire" / "SOC.elf")

INJ = {"NONE": 0, "UV": 1, "OV": 2, "OT": 3, "UT": 4, "OC": 5, "INA": 6, "NTC": 7, "FROZEN": 8}
BIT = {"UV": 1, "OV": 2, "OT": 4, "OC": 8, "INA": 16, "NTC": 32, "FROZEN": 64, "UT": 128}

def sym(name):
    out = subprocess.run([NM, ELF], capture_output=True, text=True).stdout
    m = re.search(r"^([0-9a-f]{8}) \w " + re.escape(name) + r"$", out, re.M)
    return int(m.group(1), 16)

A_STATUS, A_CMD, A_INJ = sym("g_bms_status"), sym("g_bms_swd_cmd"), sym("g_bms_swd_inject")

def cli(*args):
    r = subprocess.run([CLI, "-c", "port=SWD", "mode=HOTPLUG", *args], capture_output=True, text=True)
    return r.stdout

def status():
    out = cli("-r32", hex(A_STATUS), "28")
    words = [int(w, 16) for w in re.findall(r"0x[0-9A-Fa-f]{8}\s*:\s*((?:[0-9A-Fa-f]{8}\s*)+)", out)[0].split()] \
        if False else [int(w, 16) for line in re.findall(r"0x[0-9A-F]{8}\s*:\s*([0-9A-F ]+)", out) for w in line.split()]
    b = b"".join(w.to_bytes(4, "little") for w in words[:7])
    return {
        "magic": int.from_bytes(b[0:4], "little"), "frames": int.from_bytes(b[4:8], "little"),
        "overruns": int.from_bytes(b[8:12], "little"),
        "warn": (int.from_bytes(b[12:14], "little"), int.from_bytes(b[14:16], "little")),
        "fault": (int.from_bytes(b[16:18], "little"), int.from_bytes(b[18:20], "little")),
        "mode": b[20], "load": (b[21], b[22]), "inject": (b[23], b[24]),
    }

def inject(cell, name):
    cli("-w8", hex(A_INJ + cell - 1), hex(INJ[name]))

def command(name):
    cli("-w8", hex(A_CMD), "0x1" if name == "RESET" else "0x2")

fails = 0

def check(cond, msg, st):
    global fails
    print(("PASS " if cond else "FAIL ") + msg + f"   [warn={st['warn']} fault={st['fault']} load={st['load']}]")
    if not cond:
        fails += 1

s0 = status()
time.sleep(2.0)
s1 = status()
print(f"magic=0x{s1['magic']:08X} mode={s1['mode']} frames {s0['frames']} -> {s1['frames']} overruns={s1['overruns']}")
check(s1["magic"] == 0xB45B0001, "task running (magic)", s1)
check(s1["mode"] == 0, "simulation mode (no INA219)", s1)
check(15 <= s1["frames"] - s0["frames"] <= 25, "about 10 frames per second", s1)
command("RESET"); time.sleep(1.0)
s = status()
check(s["load"] == (1, 1) and s["fault"] == (0, 0), "nominal: both loads on, no fault", s)

cases = [("UV", 1, 1.0), ("OV", 2, 1.0), ("OT", 1, 1.0), ("UT", 2, 1.0), ("OC", 1, 1.0),
         ("INA", 2, 1.6), ("NTC", 1, 1.0), ("FROZEN", 2, 6.0)]
for name, cell, wait in cases:
    other = 3 - cell
    inject(cell, name); time.sleep(wait)
    s = status()
    check((s["fault"][cell - 1] & BIT[name]) and s["load"][cell - 1] == 0 and s["load"][other - 1] == 1,
          f"{name} on cell {cell}: latched fault, load {cell} off, other cell still on", s)
    command("CLEAR"); time.sleep(0.5)
    s = status()
    if name != "FROZEN":
        check(s["fault"][cell - 1] & BIT[name], f"{name}: CLEAR refused while the cause is present", s)
    inject(cell, "NONE"); time.sleep(0.5)
    command("CLEAR"); time.sleep(0.5)
    s = status()
    check(s["fault"][cell - 1] == 0 and s["load"][cell - 1] == 1, f"{name}: CLEAR accepted once the cause is gone", s)

inject(1, "UV"); time.sleep(1.0)
command("RESET"); time.sleep(1.0)
s = status()
check(s["fault"] == (0, 0) and s["load"] == (1, 1) and s["inject"] == (0, 0), "RESET clears injections and faults", s)
check(s["overruns"] == 0, "no 100 ms overrun during the whole test", s)
print("ALL PASS" if fails == 0 else f"{fails} FAILURE(S)")
sys.exit(1 if fails else 0)
