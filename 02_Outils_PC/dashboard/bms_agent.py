from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque

C_NOM_AH = 2.9
MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-4-hydrogen")
MODEL = MODELS[0]
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

ALARM_BITS = ((1, "sous-tension"), (2, "surtension"), (4, "surchauffe"), (8, "surintensité"),
              (16, "capteur INA219 perdu"), (32, "capteur de température DHT22 perdu"), (64, "mesure figée"),
              (128, "température trop basse"))

THRESHOLDS = ("Seuils firmware (défaut verrouillé + LED d'alarme + message « retirer le cavalier Jn » ; pas d'interrupteur électronique sur ce banc, la charge est coupée à la main en retirant le cavalier) : V < 3,00 V pendant 0,5 s ; "
              "V > 4,25 V ; T > 45 °C ; T < 0 °C ; |I| > 1,5 A pendant 0,3 s ; INA219 muet 1 s ; "
              "capteur de température DHT22 sans lecture valide 0,5 s ; V et I figés 5 s. Avertissements : V < 3,10 V, V > 4,20 V, T > 40 °C. "
              "Réarmement : bouton CLEAR, accepté seulement si la cause a disparu (sous-tension : V >= 3,20 V).")

def alarm_names(mask: int) -> list[str]:
    return [n for b, n in ALARM_BITS if mask & b]

def load_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = str(winreg.QueryValueEx(k, "GEMINI_API_KEY")[0]).strip()
        except OSError:
            key = ""
    return key

class BmsDataStore:
    def __init__(self, history_s: int = 7200):
        self.lock = threading.Lock()
        self.hist = deque(maxlen=history_s)
        self.events = deque(maxlen=200)
        self.live = None
        self.stat = None
        self.frames = 0
        self.connected = False
        self.source = "-"
        self._last_hist_t = None
        self._prev_fault = (0, 0)
        self._prev_warn = (0, 0)
        self._pending_events = []
        self.energy_wh = [0.0, 0.0]
        self.charge_ah = [0.0, 0.0]
        self._last_t = None
        self.t0 = None

    def reset(self):
        with self.lock:
            self.__init__(self.hist.maxlen)

    def on_frame(self, tel: dict, stat: dict | None):
        with self.lock:
            t = float(tel["time_s"])
            if self.t0 is None:
                self.t0 = t
            if self._last_t is not None and 0.0 < t - self._last_t < 5.0:
                dt = t - self._last_t
                for c in (1, 2):
                    v, i = tel[f"v{c}"], tel[f"i{c}"]
                    self.energy_wh[c - 1] += abs(v * i) * dt / 3600.0
                    self.charge_ah[c - 1] += abs(i) * dt / 3600.0
            self._last_t = t
            self.live = dict(tel)
            self.stat = stat
            self.frames += 1
            if self._last_hist_t is None or t - self._last_hist_t >= 1.0:
                self._last_hist_t = t
                self.hist.append({k: tel[k] for k in ("time_s", "v1", "i1", "t1", "soc1_fnn", "soc1_cc",
                                                      "v2", "i2", "t2", "soc2_fnn", "soc2_cc")})
            if stat is not None:
                for c in (0, 1):
                    new_f = stat["fault"][c] & ~self._prev_fault[c]
                    clr_f = self._prev_fault[c] & ~stat["fault"][c]
                    new_w = stat["warn"][c] & ~self._prev_warn[c] & ~stat["fault"][c]
                    for kind, mask in (("fault", new_f), ("cleared", clr_f), ("warn", new_w)):
                        for name in alarm_names(mask):
                            ev = {"t": round(t, 1), "cell": c + 1, "kind": kind, "alarm": name,
                                  "v": round(tel[f"v{c + 1}"], 3), "i": round(tel[f"i{c + 1}"], 3),
                                  "temp": round(tel[f"t{c + 1}"], 1), "clock": time.strftime("%H:%M:%S")}
                            self.events.append(ev)
                            self._pending_events.append(ev)
                self._prev_fault = tuple(stat["fault"])
                self._prev_warn = tuple(stat["warn"])

    def pop_events(self) -> list[dict]:
        with self.lock:
            ev, self._pending_events = self._pending_events, []
            return ev

    def window(self, seconds: float) -> list[dict]:
        with self.lock:
            if not self.hist:
                return []
            t_end = self.hist[-1]["time_s"]
            return [h for h in self.hist if h["time_s"] >= t_end - seconds]

def _cell_live(store: BmsDataStore, c: int) -> dict:
    tel, st = store.live, store.stat
    d = {"tension_V": round(tel[f"v{c}"], 3), "courant_A": round(tel[f"i{c}"], 3),
         "puissance_W": round(abs(tel[f"v{c}"] * tel[f"i{c}"]), 2), "temperature_C": round(tel[f"t{c}"], 1),
         "soc_fnn_pct": round(100 * tel[f"soc{c}_fnn"], 1), "soc_coulomb_pct": round(100 * tel[f"soc{c}_cc"], 1)}
    if st is not None:
        d["decharge"] = "autorisée" if st["load"][c - 1] else "INTERDITE (retirer le cavalier)"
        d["defauts_verrouilles"] = alarm_names(st["fault"][c - 1]) or ["aucun"]
        d["avertissements"] = alarm_names(st["warn"][c - 1]) or ["aucun"]
        if st["mode"] == 0 and st["soct"][c - 1] >= 0:
            d["soc_vrai_simulation_pct"] = round(100 * st["soct"][c - 1], 1)
    return d

def tool_get_live_status(store: BmsDataStore, **_) -> dict:
    if store.live is None:
        return {"erreur": "aucune trame reçue : le dashboard n'est pas connecté au banc"}
    st = store.stat
    mode = "sans trame $STAT (démo PC ou ancien firmware)" if st is None else ("simulation embarquée" if st["mode"] == 0
                                                                       else "capteurs réels")
    return {"connexion": store.source, "mode_banc": mode, "trames_recues": store.frames,
            "duree_session_s": round(store.live["time_s"] - (store.t0 or 0.0), 1),
            "cellule_1": _cell_live(store, 1), "cellule_2": _cell_live(store, 2)}

def _stats(vals: list[float]) -> dict:
    if not vals:
        return {}
    return {"min": round(min(vals), 3), "max": round(max(vals), 3), "moyenne": round(sum(vals) / len(vals), 3),
            "debut": round(vals[0], 3), "fin": round(vals[-1], 3)}

def tool_get_history(store: BmsDataStore, window_s: float = 600, cell: int = 0, **_) -> dict:
    w = store.window(float(window_s))
    if len(w) < 2:
        return {"erreur": "historique insuffisant (moins de 2 s de données)"}
    out = {"fenetre_demandee_s": window_s, "fenetre_disponible_s": round(w[-1]["time_s"] - w[0]["time_s"], 1)}
    for c in ((1, 2) if int(cell) not in (1, 2) else (int(cell),)):
        dur_min = max((w[-1]["time_s"] - w[0]["time_s"]) / 60.0, 1e-6)
        soc = [100 * h[f"soc{c}_fnn"] for h in w]
        out[f"cellule_{c}"] = {
            "tension_V": _stats([h[f"v{c}"] for h in w]), "courant_A": _stats([h[f"i{c}"] for h in w]),
            "temperature_C": _stats([h[f"t{c}"] for h in w]), "soc_fnn_pct": _stats(soc),
            "pente_soc_pct_par_min": round((soc[-1] - soc[0]) / dur_min, 3),
            "pente_temperature_C_par_min": round((w[-1][f"t{c}"] - w[0][f"t{c}"]) / dur_min, 3),
        }
    return out

def tool_get_alarm_events(store: BmsDataStore, limit: int = 10, **_) -> dict:
    with store.lock:
        ev = list(store.events)[-int(limit):]
    st = store.stat
    active = None if st is None else {f"cellule_{c + 1}": {"defauts": alarm_names(st["fault"][c]) or ["aucun"],
                                                           "avertissements": alarm_names(st["warn"][c]) or ["aucun"]}
                                      for c in (0, 1)}
    return {"etat_actuel": active, "evenements_recents": ev, "rappel_seuils": THRESHOLDS}

def tool_estimate_time_remaining(store: BmsDataStore, cell: int = 0, **_) -> dict:
    out = {}
    for c in ((1, 2) if int(cell) not in (1, 2) else (int(cell),)):
        res = {}
        for label, win in (("60s", 60), ("5min", 300)):
            w = store.window(win)
            if len(w) >= 5:
                res[label] = sum(h[f"i{c}"] for h in w) / len(w)
        if not res or store.live is None:
            out[f"cellule_{c}"] = {"erreur": "historique insuffisant (5 s minimum)"}
            continue
        i_vals = [abs(v) for v in res.values()]
        if max(i_vals) < 0.05:
            out[f"cellule_{c}"] = {"etat": "au repos ou coupée (courant moyen < 50 mA) : pas de décharge en cours"}
            continue
        socs = [store.live[f"soc{c}_fnn"], store.live[f"soc{c}_cc"]]
        lo = min(socs) * C_NOM_AH / max(i_vals) * 60.0
        hi = max(socs) * C_NOM_AH / max(min(i_vals), 0.05) * 60.0
        out[f"cellule_{c}"] = {
            "courant_moyen_A": {k: round(v, 3) for k, v in res.items()},
            "autonomie_min": round(lo, 1), "autonomie_max": round(hi, 1),
            "methode": "SOC (FNN et Coulomb) x 2,9 Ah / |courant moyen| ; fourchette = écarts entre les deux SOC "
                       "et entre les moyennes 60 s et 5 min. Estimation jusqu'à SOC 0 ; la coupure firmware "
                       "à 3,0 V peut arriver un peu avant.",
        }
    return out

def tool_compare_fnn_vs_coulomb(store: BmsDataStore, window_s: float = 3600, cell: int = 0, **_) -> dict:
    w = store.window(float(window_s))
    if len(w) < 5:
        return {"erreur": "historique insuffisant (5 s minimum)"}
    out = {"fenetre_s": round(w[-1]["time_s"] - w[0]["time_s"], 1),
           "attention": "le Coulomb counting n'est une référence que s'il est parti d'un SOC connu "
                        "(en simulation : SOC vrai) avec la capacité réelle de la cellule"}
    for c in ((1, 2) if int(cell) not in (1, 2) else (int(cell),)):
        e = [100 * (h[f"soc{c}_fnn"] - h[f"soc{c}_cc"]) for h in w]
        half = len(e) // 2
        out[f"cellule_{c}"] = {
            "rmse_pct": round(math.sqrt(sum(x * x for x in e) / len(e)), 2),
            "biais_moyen_pct": round(sum(e) / len(e), 2), "ecart_max_pct": round(max(e, key=abs), 2),
            "ecart_actuel_pct": round(e[-1], 2),
            "derive": "l'écart grandit" if abs(sum(e[half:]) / max(len(e) - half, 1)) >
                      abs(sum(e[:half]) / max(half, 1)) + 0.5 else "écart stable",
        }
    return out

def tool_get_session_summary(store: BmsDataStore, **_) -> dict:
    if store.live is None:
        return {"erreur": "aucune donnée"}
    with store.lock:
        hist = list(store.hist)
        ev = list(store.events)
    out = {"duree_min": round((store.live["time_s"] - (store.t0 or 0)) / 60.0, 1), "trames": store.frames,
           "nombre_evenements_alarme": len(ev)}
    for c in (1, 2):
        out[f"cellule_{c}"] = {
            "energie_dechargee_Wh": round(store.energy_wh[c - 1], 3),
            "charge_dechargee_mAh": round(1000 * store.charge_ah[c - 1], 1),
            "tension_min_V": round(min((h[f"v{c}"] for h in hist), default=0), 3),
            "temperature_max_C": round(max((h[f"t{c}"] for h in hist), default=0), 1),
            "soc_fnn_debut_fin_pct": [round(100 * hist[0][f"soc{c}_fnn"], 1), round(100 * hist[-1][f"soc{c}_fnn"], 1)]
            if hist else None,
        }
    return out

TOOLS = {
    "get_live_status": (tool_get_live_status, "État instantané des 2 cellules : tension, courant, puissance, "
                        "température, SOC (FNN et Coulomb), décharge autorisée ou non, défauts et avertissements, mode du banc.",
                        {}),
    "get_history": (tool_get_history, "Statistiques sur une fenêtre passée (min, max, moyenne, début, fin, pentes) "
                    "pour la tension, le courant, la température et le SOC.",
                    {"window_s": ("NUMBER", "durée de la fenêtre en secondes (ex. 600 pour 10 min, max 7200)"),
                     "cell": ("INTEGER", "1 ou 2 ; 0 pour les deux")}),
    "get_alarm_events": (tool_get_alarm_events, "Défauts et avertissements actifs, historique horodaté des "
                         "apparitions et effacements, et rappel des seuils du firmware.",
                         {"limit": ("INTEGER", "nombre d'événements récents (défaut 10)")}),
    "estimate_time_remaining": (tool_estimate_time_remaining, "Autonomie restante estimée (fourchette en minutes) "
                                "à partir du SOC et du courant moyen.",
                                {"cell": ("INTEGER", "1 ou 2 ; 0 pour les deux")}),
    "compare_fnn_vs_coulomb": (tool_compare_fnn_vs_coulomb, "Compare le SOC du réseau de neurones INT8 et le "
                               "Coulomb counting : RMSE, biais, écart max, dérive.",
                               {"window_s": ("NUMBER", "fenêtre en secondes (défaut 3600)"),
                                "cell": ("INTEGER", "1 ou 2 ; 0 pour les deux")}),
    "get_session_summary": (tool_get_session_summary, "Bilan de l'essai : durée, trames, énergie et charge "
                            "déchargées, tension min, température max, SOC début et fin, nombre d'alarmes.", {}),
}

def run_tool(store: BmsDataStore, name: str, args: dict) -> dict:
    name = (name or "").strip()
    if name not in TOOLS:
        return {"erreur": f"outil inconnu {name}"}
    try:
        return TOOLS[name][0](store, **(args or {}))
    except Exception as exc:
        return {"erreur": f"{type(exc).__name__}: {exc}"}

SYSTEM_PROMPT = f"""Tu es Volta ⚡, l'assistant de supervision d'un banc BMS à 2 cellules Li-ion 18650
conçu par Eya et Sabrine (ENIT) : STM32F411, 2 INA219, 2 DHT22, charges résistives
branchées par cavaliers J1/J2. Le SOC est estimé par un réseau de
neurones INT8 embarqué sur un STM32 (entraîné sur la NCR18650PF à 25 °C, sensible à la température),
comparé à un Coulomb counting calculé par le dashboard.

Règles :
- Réponds en français, de façon courte et vivante (2 à 6 lignes, puces si utile, 1 ou 2 émojis maximum).
- N'invente JAMAIS une mesure : appelle toujours un outil avant de citer un chiffre. Si un outil renvoie
  une erreur ou des données insuffisantes, dis-le simplement.
- Tu ne peux rien commander. Le firmware détecte les défauts (verrouillés) et demande de retirer le cavalier ;
  il n'y a pas d'interrupteur électronique, la coupure est manuelle. Pour réarmer, l'utilisateur appuie sur CLEAR une fois la cause disparue. En cas de danger réel (chaleur,
  odeur, gonflement), conseille de débrancher la charge physiquement.
- Si le banc est en simulation, précise que les valeurs sont simulées.
- Réponds à TOUTES les parties de la question (si on te demande l'état ET l'autonomie, donne les deux).
- Pour une évolution (« ça monte ? », « tendance », « depuis 10 min »), appelle get_history : une seule
  mesure instantanée ne permet pas de dire qu'une valeur est stable. Donne les chiffres des 2 cellules séparément.
- Pour l'autonomie, appelle estimate_time_remaining et donne la fourchette en minutes.
- Mets en **gras** les valeurs clés.
{THRESHOLDS}"""

class BmsAgent:
    def __init__(self, store: BmsDataStore, api_key: str | None = None, timeout: float = 25.0):
        self.store = store
        self.api_key = load_api_key() if api_key is None else api_key
        self.timeout = timeout
        self.history: list[dict] = []
        self.force_local = False
        self.last_error = ""
        self.model = MODEL

    @property
    def online(self) -> bool:
        return bool(self.api_key) and not self.force_local

    def reset(self):
        self.history = []

    def ask(self, question: str) -> dict:
        if self.online:
            try:
                return self._ask_gemini(question)
            except Exception as exc:
                self.last_error = self._explain_error(exc)
                if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
                    self.force_local = True
                res = local_answer(self.store, question)
                res["note"] = f"Gemini indisponible ({self.last_error}) : réponse locale."
                return res
        return local_answer(self.store, question)

    @staticmethod
    def _declarations() -> list[dict]:
        decls = []
        for name, (_, desc, params) in TOOLS.items():
            d = {"name": name, "description": desc}
            if params:
                d["parameters"] = {"type": "OBJECT",
                                   "properties": {k: {"type": t, "description": ds} for k, (t, ds) in params.items()}}
            decls.append(d)
        return decls

    def _post(self, contents: list[dict]) -> dict:
        body = {"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]}, "contents": contents,
                "tools": [{"functionDeclarations": self._declarations()}],
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": 900}}
        data = json.dumps(body).encode("utf-8")
        order = [self.model] + [m for m in MODELS if m != self.model]
        last = None
        for model in order:
            req = urllib.request.Request(API_URL.format(model=model), data=data,
                                         headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    self.model = model
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code not in (404, 500, 503):
                    raise
                last = exc
        raise last

    def _ask_gemini(self, question: str) -> dict:
        contents = self.history[-16:] + [{"role": "user", "parts": [{"text": question}]}]
        used = []
        for _ in range(5):
            data = self._post(contents)
            cand = (data.get("candidates") or [{}])[0]
            content = cand.get("content") or {"role": "model", "parts": []}
            content.setdefault("role", "model")
            contents.append(content)
            calls = [p["functionCall"] for p in content.get("parts", []) if "functionCall" in p]
            if not calls:
                text = "".join(p.get("text", "") for p in content.get("parts", [])).strip()
                if not text:
                    raise RuntimeError(f"réponse vide ({cand.get('finishReason', '?')})")
                self.history = contents[-16:]
                return {"text": text, "source": "gemini", "tools": used, "note": ""}
            parts = []
            for call in calls:
                used.append(call["name"].strip())
                parts.append({"functionResponse": {"name": call["name"],
                                                   "response": run_tool(self.store, call["name"], call.get("args", {}))}})
            contents.append({"role": "user", "parts": parts})
        raise RuntimeError("trop d'appels d'outils")

    @staticmethod
    def _explain_error(exc: Exception) -> str:
        if isinstance(exc, urllib.error.HTTPError):
            try:
                msg = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
            except Exception:
                msg = ""
            if exc.code == 403 and "free tier is not available" in msg:
                return "offre gratuite indisponible pour ce compte Google (compte école ?)"
            return {400: "requête refusée", 401: "clé invalide", 403: "clé refusée",
                    429: "quota gratuit atteint"}.get(exc.code, f"HTTP {exc.code}")
        if isinstance(exc, urllib.error.URLError):
            return "pas d'internet"
        return str(exc)[:80]

def _norm(s: str) -> str:
    s = s.lower()
    for a, b in (("é", "e"), ("è", "e"), ("ê", "e"), ("à", "a"), ("ç", "c"), ("ô", "o"), ("î", "i"), ("û", "u")):
        s = s.replace(a, b)
    return s

def _window_from_text(q: str, default: float) -> float:
    m = re.search(r"(\d+)\s*(h|heure|min|mn|s\b|sec)", q)
    if not m:
        return default
    n, u = float(m.group(1)), m.group(2)
    return n * 3600 if u.startswith("h") else (n * 60 if u.startswith("m") else n)

def _cell_from_text(q: str) -> int:
    m = re.search(r"(cellule|cell|c)\s*([12])\b", q)
    return int(m.group(2)) if m else 0

def local_answer(store: BmsDataStore, question: str) -> dict:
    q = _norm(question)
    cell = _cell_from_text(q)
    intents = [
        ("frames", r"trame|frame|combien de donnee|debit|10 ?hz|connexion|connecte"),
        ("tte", r"autonomie|temps restant|\breste|combien de temps|\btte\b|fin de decharge"),
        ("compare", r"compar|coulomb|\bfnn\b|ia vs|reseau|precision|rmse|erreur|ecart"),
        ("summary", r"resume|bilan|rapport|session|essai|energie|\bwh\b|mah"),
        ("alerts", r"alert|defaut|probleme|danger|cavalier|coup|securit|protection|warn|anomal|\bbien\b|\bok\b|normal"),
        ("history", r"histor|tendance|evolution|dernier|derniere|minute|heure|pente|monte|baisse|chauff|\d+\s*(min|mn|h|s)\b"),
        ("status", r"etat|soc|tension|courant|temperature|puissance|charge|batterie|cellule|valeur|mesure"),
        ("help", r"aide|help|que peux|quoi faire|bonjour|salut|hello|merci"),
    ]
    intent = next((name for name, pat in intents if re.search(pat, q)), "unknown")
    if store.live is None and intent not in ("help", "unknown"):
        return _res("🔌 Pas encore de données : connectez le dashboard au banc (ou lancez la démo), "
                    "puis reposez votre question.", [])

    if intent == "help" or intent == "unknown":
        lead = "Je n'ai pas compris cette question en mode local. " if intent == "unknown" else "Bonjour 👋 "
        return _res(lead + "Je peux répondre sur :\n• l'**état** des cellules (« état de la cellule 2 »)\n"
                    "• les **alertes** et les cavaliers (« y a-t-il un défaut ? »)\n• l'**autonomie** restante\n"
                    "• **IA vs Coulomb** (« compare sur 10 min »)\n• la **tendance** (« température sur 5 min »)\n"
                    "• le **bilan** de l'essai\nAvec Gemini (clé GEMINI_API_KEY + internet), je comprends tout le reste.", [])

    if intent == "status":
        d = tool_get_live_status(store)
        lines = [f"📊 **{d['mode_banc']}** · {d['trames_recues']} trames"]
        for c in ((1, 2) if cell == 0 else (cell,)):
            x = d[f"cellule_{c}"]
            lines.append(f"• **C{c}** : SOC **{x['soc_fnn_pct']} %** (Coulomb {x['soc_coulomb_pct']} %) · "
                         f"{x['tension_V']} V · {x['courant_A']} A · {x['temperature_C']} °C"
                         + (f" · décharge {x['decharge'].split(' ')[0]}" if "decharge" in x else ""))
        return _res("\n".join(lines), ["get_live_status"])

    if intent == "alerts":
        d = tool_get_alarm_events(store, limit=3)
        if d["etat_actuel"] is None:
            return _res("ℹ️ Le firmware n'envoie pas de trame $STAT : je ne connais pas l'état des protections.",
                        ["get_alarm_events"])
        lines, any_bad = [], False
        for c in (1, 2):
            a = d["etat_actuel"][f"cellule_{c}"]
            if a["defauts"] != ["aucun"]:
                any_bad = True
                lines.append(f"⛔ **C{c} en défaut** : {', '.join(a['defauts'])} → retirer J{c}, puis CLEAR une fois la cause disparue")
            elif a["avertissements"] != ["aucun"]:
                any_bad = True
                lines.append(f"⚠️ **C{c}** : avertissement {', '.join(a['avertissements'])}")
            else:
                lines.append(f"✅ **C{c}** : aucun défaut")
        if d["evenements_recents"]:
            e = d["evenements_recents"][-1]
            lines.append(f"Dernier événement : {e['clock']} · C{e['cell']} · {e['alarm']} ({e['kind']})")
        head = "Tout va bien 🙂" if not any_bad else "Attention :"
        return _res(head + "\n" + "\n".join(lines), ["get_alarm_events"])

    if intent == "tte":
        d = tool_estimate_time_remaining(store, cell=cell)
        lines = ["⏳ **Autonomie estimée**"]
        for k, x in d.items():
            c = k[-1]
            if "erreur" in x:
                lines.append(f"• C{c} : {x['erreur']}")
            elif "etat" in x:
                lines.append(f"• C{c} : {x['etat']}")
            else:
                lo, hi = round(x["autonomie_min"]), round(x["autonomie_max"])
                rng = f"≈ {lo} min" if lo == hi else f"{lo} à {hi} min"
                lines.append(f"• C{c} : **{rng}** "
                             f"(courant moyen {list(x['courant_moyen_A'].values())[-1]} A)")
        lines.append("Fourchette : SOC FNN/Coulomb × 2,9 Ah ÷ courant moyen ; la coupure à 3,0 V peut arriver avant.")
        return _res("\n".join(lines), ["estimate_time_remaining"])

    if intent == "compare":
        w = _window_from_text(q, 3600)
        d = tool_compare_fnn_vs_coulomb(store, window_s=w, cell=cell)
        if "erreur" in d:
            return _res("📉 " + d["erreur"], ["compare_fnn_vs_coulomb"])
        lines = [f"🧠 **IA (FNN INT8) vs Coulomb** sur {d['fenetre_s'] / 60:.1f} min"]
        for k, x in d.items():
            if k.startswith("cellule_"):
                lines.append(f"• C{k[-1]} : RMSE **{x['rmse_pct']} %**, biais {x['biais_moyen_pct']:+} %, "
                             f"écart actuel {x['ecart_actuel_pct']:+} % ({x['derive']})")
        lines.append("⚠️ Le Coulomb n'est une vraie référence que s'il part d'un SOC connu.")
        return _res("\n".join(lines), ["compare_fnn_vs_coulomb"])

    if intent == "summary":
        d = tool_get_session_summary(store)
        lines = [f"📝 **Bilan** : {d['duree_min']} min, {d['trames']} trames, {d['nombre_evenements_alarme']} alarme(s)"]
        for c in (1, 2):
            x = d[f"cellule_{c}"]
            lines.append(f"• C{c} : **{x['charge_dechargee_mAh']} mAh** / {x['energie_dechargee_Wh']} Wh, "
                         f"Vmin {x['tension_min_V']} V, Tmax {x['temperature_max_C']} °C")
        return _res("\n".join(lines), ["get_session_summary"])

    if intent == "history":
        w = _window_from_text(q, 600)
        d = tool_get_history(store, window_s=w, cell=cell)
        if "erreur" in d:
            return _res("📈 " + d["erreur"], ["get_history"])
        lines = [f"📈 **Tendance sur {d['fenetre_disponible_s'] / 60:.1f} min**"]
        for k, x in d.items():
            if k.startswith("cellule_"):
                t = x["temperature_C"]
                lines.append(f"• C{k[-1]} : SOC {x['soc_fnn_pct']['debut']}→{x['soc_fnn_pct']['fin']} % "
                             f"({x['pente_soc_pct_par_min']:+} %/min), T {t['min']}–{t['max']} °C "
                             f"({x['pente_temperature_C_par_min']:+} °C/min), V min {x['tension_V']['min']} V")
        return _res("\n".join(lines), ["get_history"])

    d = tool_get_live_status(store)
    return _res(f"📡 **{d['trames_recues']} trames** reçues en {d['duree_session_s'] / 60:.1f} min "
                f"(≈ 10 par seconde) · source : {d['connexion']} · mode : {d['mode_banc']}", ["get_live_status"])

def _res(text: str, tools: list[str]) -> dict:
    return {"text": text, "source": "local", "tools": tools, "note": ""}

def alert_card_text(ev: dict) -> str:
    if ev["kind"] == "fault":
        return (f"⛔ C{ev['cell']} EN DÉFAUT — {ev['alarm']}\n{ev['v']} V · {ev['i']} A · {ev['temp']} °C · {ev['clock']}\n"
                "Retirez le cavalier J" + str(ev['cell']) + ", puis CLEAR quand la cause a disparu.")
    if ev["kind"] == "warn":
        return f"⚠️ C{ev['cell']} — avertissement {ev['alarm']}\n{ev['v']} V · {ev['temp']} °C · {ev['clock']}"
    return f"✅ C{ev['cell']} — {ev['alarm']} effacé · {ev['clock']}"
