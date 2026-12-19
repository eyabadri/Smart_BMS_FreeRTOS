import math
import time
import tkinter as tk

import bms_agent as A
import ihm_bms_dashboard as dash

def _store(seconds=300, fault_window=(200, 220)):
    s = A.BmsDataStore()
    for k in range(int(seconds * 10)):
        t = k / 10
        soc1, soc2 = 0.9 - t * 1.6 / 10440, 0.85 - t * 1.7 / 10440
        f1 = 1 if fault_window[0] < t < fault_window[1] else 0
        s.on_frame(dict(time_s=t, v1=3.9, i1=-1.6 + 0.3 * math.sin(t / 5), t1=26 + t / 300, soc1_fnn=soc1 + 0.03,
                        soc1_cc=soc1, v2=3.85, i2=-1.7, t2=27, soc2_fnn=soc2 + 0.05, soc2_cc=soc2),
                   {"mode": 0, "warn": (f1, 0), "fault": (f1, 0), "load": (1 - f1, 1), "soct": (soc1, soc2)})
    return s

def test_store_events_and_tools():
    s = _store()
    ev = s.pop_events()
    assert [(e["kind"], e["alarm"], e["cell"]) for e in ev] == [("fault", "sous-tension", 1), ("cleared", "sous-tension", 1)]
    assert len(s.hist) == 300
    tte = A.tool_estimate_time_remaining(s, cell=1)["cellule_1"]
    assert 80 < tte["autonomie_min"] <= tte["autonomie_max"] < 110
    cmp_ = A.tool_compare_fnn_vs_coulomb(s, window_s=120)
    assert abs(cmp_["cellule_1"]["rmse_pct"] - 3.0) < 0.1 and abs(cmp_["cellule_2"]["rmse_pct"] - 5.0) < 0.1
    summ = A.tool_get_session_summary(s)
    assert summ["trames"] == 3000 and summ["cellule_2"]["charge_dechargee_mAh"] > 100

def test_local_intents():
    s = _store()
    cases = {"tout est bien ?": "get_alarm_events", "ya til des defauts?": "get_alarm_events",
             "il reste combien ?": "estimate_time_remaining", "compare IA vs coulomb": "compare_fnn_vs_coulomb",
             "température sur 5 min": "get_history", "combien de trames ?": "get_live_status",
             "fais le bilan": "get_session_summary", "état cellule 2": "get_live_status"}
    for q, tool in cases.items():
        assert A.local_answer(s, q)["tools"] == [tool], q
    assert A.local_answer(s, "quelle couleur est le ciel")["tools"] == []

def test_agent_falls_back_without_key():
    ag = A.BmsAgent(_store(), api_key="")
    r = ag.ask("y a-t-il un défaut ?")
    assert r["source"] == "local" and "C1" in r["text"]

def test_chat_panel_round_trip():
    root = tk.Tk()
    root.withdraw()
    try:
        app = dash.BMSDashboardApp(root, auto_demo=True)
        app.agent.api_key = ""
        for _ in range(20):
            app._update_loop()
        app._send_chat_message("il reste combien de temps ?")
        t0 = time.time()
        while app.chat_busy and time.time() - t0 < 5:
            app._poll_agent_events()
            time.sleep(0.02)
        assert not app.chat_busy and len(app._bubbles) >= 3
        assert getattr(app, "_typing_row", None) is None
        app._stop_demo()
    finally:
        root.destroy()
