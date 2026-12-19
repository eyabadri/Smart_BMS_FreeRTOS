import csv
import glob
import os
import socket
import tempfile
import threading
import time
import tkinter as tk

import bms_chatbot as bot
import ihm_bms_dashboard as dash
import simulateur_bms as sim

def test_simulator_and_dashboard_pipeline():
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    t = threading.Thread(target=sim.run_server, args=("127.0.0.1", port, 5.0), daemon=True)
    t.start()
    time.sleep(0.25)

    frames = []
    with socket.create_connection(("127.0.0.1", port), timeout=3.0) as s:
        buf = ""
        while len(frames) < 5:
            buf += s.recv(1024).decode("ascii")
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                line = line.strip()
                if line:
                    frames.append(line)

    assert len(frames) >= 5, f"Attendu >= 5 trames, recu {len(frames)}"
    assert all(f.startswith("$DATA,") for f in frames)

    root = tk.Tk()
    root.withdraw()
    try:
        app = dash.BMSDashboardApp(root)
        with tempfile.TemporaryDirectory() as tmpdir:
            app._start_recording(directory=tmpdir)
            for f in frames:
                assert app._parse_telemetry(f) is True

            assert app._parse_telemetry("$DATA,99900,2.8500,-1.5000,46.20,0.0200,3.8000,-1.2000,26.00,0.7000")
            app._refresh_widgets()
            banner_txt = app.banner_alert.cget("text")
            assert "SOUS-TENSION" in banner_txt and "SURCHAUFFE" in banner_txt, banner_txt

            app._stop_recording()
            csv_files = glob.glob(os.path.join(tmpdir, "logs", "log_bms_*.csv"))
            assert len(csv_files) == 1
            with open(csv_files[0], newline="", encoding="utf-8") as cf:
                rows = list(csv.reader(cf))
            assert len(rows) == len(frames) + 2
            assert len(rows[0]) == 12
    finally:
        root.destroy()

    print(f"OK : {len(frames)} trames TCP recues, parsees, Coulomb Counting & CSV & alertes valides.")

def test_offline_demo_mode():
    root = tk.Tk()
    root.withdraw()
    try:
        app = dash.BMSDashboardApp(root, auto_demo=True)
        assert app.is_demo is True
        for _ in range(5):
            app._update_loop()
        app._update_plots()
        assert app.total_frames >= 5, f"Attendu >= 5 trames demo, obtenu {app.total_frames}"
        assert len(app.buf_v1) >= 5
        app._stop_demo()
        assert app.is_demo is False
    finally:
        root.destroy()

    print("OK : Mode demo sans reseau valide (trames et courbes alimentees sans socket).")

def test_chatbot_local_and_context():
    with tempfile.TemporaryDirectory() as tmpdir:
        cb = bot.BMSChatbot(base_dir=tmpdir)
        cb.api_key = ""
        snap = {
            "connected": True, "is_demo": False, "frames": 120, "time_s": 12.0,
            "v1": 2.95, "i1": 0.0, "t1": 27.5, "soc1_fnn": 0.12, "soc1_cc": 0.10, "rmse1": 2.1,
            "v2": 3.85, "i2": -1.5, "t2": 26.2, "soc2_fnn": 0.78, "soc2_cc": 0.75, "rmse2": 1.8,
            "stat": {"mode": 0, "warn": (1, 0), "fault": (1, 0), "load": (0, 1)},
            "c_nom_ah": 2.9,
        }
        ctx = bot.format_bms_context(snap)
        assert "Décharge INTERDITE (retirer J1)" in ctx
        assert "SOUS-TENSION" in ctx

        rep_alert, src = cb.ask("Y a-t-il une alerte ?", snap)
        assert src == "Local" and "CLEAR" in rep_alert

        rep_tte, _ = cb.ask("Quelle est l'autonomie ?", snap)
        assert "Cellule 2" in rep_tte and "min" in rep_tte

        rep_cmp, _ = cb.ask("Compare IA et Coulomb", snap)
        assert "RMSE" in rep_cmp

if __name__ == "__main__":
    test_simulator_and_dashboard_pipeline()
    test_offline_demo_mode()
    test_chatbot_local_and_context()
