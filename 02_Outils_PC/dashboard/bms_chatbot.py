import json
import os
import urllib.error
import urllib.request

GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)
KEY_FILENAME = ".gemini_api_key"

SYSTEM_PROMPT = (
    "Tu es l'assistant embarqué intelligent du projet Smart BMS 2 Cellules (ENIT / ACTIA). "
    "Architecture : STM32F411 à 84 MHz sous FreeRTOS (10 Hz), modèle FNN INT8 (5->64->32->1), "
    "2 INA219 (tension/courant), 2 DHT22 (température), charges résistives branchées par cavaliers J1/J2. "
    "Protection logicielle déterministe (UV < 3.00 V réarmement >= 3.20 V, OV > 4.25 V, OT > 45 °C, "
    "warn > 40 °C, OC > 1.5 A) : défaut verrouillé + LED d'alarme + demande de retirer le cavalier ; "
    "pas d'interrupteur électronique, la coupure est manuelle. Liaison PC par USB-série (FTDI). "
    "Réponds en français, de manière claire, technique et concise (3 à 6 phrases max). "
    "Appuie-toi EXCLUSIVEMENT sur les mesures temps réel fournies dans le contexte."
)

ALARM_LABELS = (
    (1, "SOUS-TENSION (<3.00 V)"),
    (2, "SURTENSION (>4.25 V)"),
    (4, "SURCHAUFFE (>55 °C)"),
    (8, "SURINTENSITÉ (>3.0 A)"),
    (16, "INA219 PERDU"),
    (32, "CAPTEUR TEMP. (DHT22) PERDU"),
    (64, "MESURE FIGÉE"),
    (128, "TEMP. BASSE (<0 °C)"),
)

def decode_alarm_mask(mask: int) -> str:
    names = [label for bit, label in ALARM_LABELS if mask & bit]
    return ", ".join(names) if names else "Aucun"

def format_bms_context(snapshot: dict) -> str:
    stat = snapshot.get("stat")
    mode_str = "Inconnu"
    if stat is not None:
        mode_str = "SIMULATION STM32" if stat.get("mode", 0) == 0 else "CAPTEURS RÉELS"
    elif snapshot.get("is_demo"):
        mode_str = "DÉMO LOCALE PC"

    lines = [
        f"Connexion: {'CONNECTÉ' if snapshot.get('connected') else 'DÉCONNECTÉ'} | "
        f"Mode: {mode_str} | Trames: {snapshot.get('frames', 0)} | "
        f"Temps: {snapshot.get('time_s', 0.0):.1f} s"
    ]

    for idx in (1, 2):
        v = snapshot.get(f"v{idx}", 0.0)
        i = snapshot.get(f"i{idx}", 0.0)
        t = snapshot.get(f"t{idx}", 25.0)
        soc_fnn = snapshot.get(f"soc{idx}_fnn", 0.0) * 100.0
        soc_cc = snapshot.get(f"soc{idx}_cc", 0.0) * 100.0
        rmse = snapshot.get(f"rmse{idx}", 0.0)
        tte_min = (
            (snapshot.get(f"soc{idx}_fnn", 0.0) * snapshot.get("c_nom_ah", 2.9) / abs(i)) * 60.0
            if abs(i) > 0.05
            else float("inf")
        )
        tte_str = f"{tte_min:.1f} min" if tte_min < 1e5 else "∞ (courant nul)"

        prot_str = "N/A"
        if stat is not None:
            c_idx = idx - 1
            dech = "AUTORISÉE" if stat["load"][c_idx] else f"INTERDITE (retirer J{idx})"
            w = decode_alarm_mask(stat["warn"][c_idx])
            f = decode_alarm_mask(stat["fault"][c_idx])
            prot_str = f"Décharge {dech} | Warn: {w} | Défaut verrouillé: {f}"

        lines.append(
            f"Cellule {idx}: SOC_FNN={soc_fnn:.1f}%, SOC_Coulomb={soc_cc:.1f}%, "
            f"RMSE={rmse:.2f}%, V={v:.3f} V, I={i:.3f} A, P={abs(v*i):.2f} W, "
            f"T={t:.1f} °C, TTE≈{tte_str} | {prot_str}"
        )

    return "\n".join(lines)

class BMSChatbot:

    def __init__(self, base_dir: str | None = None):
        self.base_dir = base_dir or os.path.dirname(os.path.abspath(__file__))
        self.key_path = os.path.join(self.base_dir, KEY_FILENAME)
        self.api_key = self._load_api_key()
        self.history: list[dict] = []

    def _load_api_key(self) -> str:
        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if env_key:
            return env_key
        if os.path.isfile(self.key_path):
            try:
                with open(self.key_path, "r", encoding="utf-8") as f:
                    return f.read().strip()
            except OSError:
                return ""
        return ""

    def set_api_key(self, key: str, persist: bool = True) -> None:
        self.api_key = key.strip()
        if persist:
            try:
                with open(self.key_path, "w", encoding="utf-8") as f:
                    f.write(self.api_key)
            except OSError:
                pass

    def has_api_key(self) -> bool:
        return bool(self.api_key)

    def reset_history(self) -> None:
        self.history.clear()

    def ask(self, question: str, snapshot: dict, timeout: float = 15.0) -> tuple[str, str]:
        q = question.strip()
        if not q:
            return ("Posez une question sur les cellules, les alertes ou le modèle IA.", "Local")

        ctx = format_bms_context(snapshot)

        if not self.api_key:
            return (self.local_fallback_reply(q, snapshot), "Local")

        try:
            answer = self._call_gemini(q, ctx, timeout=timeout)
            return (answer, "Gemini")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError) as exc:
            local = self.local_fallback_reply(q, snapshot)
            return (f"[Hors-ligne : {exc}]\n\n{local}", "Local")

    def _call_gemini(self, question: str, context: str, timeout: float = 15.0) -> str:
        user_msg = (
            f"[TÉLÉMÉTRIE BMS EN DIRECT]\n{context}\n\n"
            f"[QUESTION UTILISATEUR]\n{question}"
        )

        contents = list(self.history[-12:]) + [
            {"role": "user", "parts": [{"text": user_msg}]}
        ]
        payload = {
            "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 450},
        }

        req = urllib.request.Request(
            f"{GEMINI_ENDPOINT}?key={self.api_key}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))

        candidates = body.get("candidates", [])
        if not candidates:
            raise ValueError("Réponse Gemini vide")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ValueError("Texte Gemini vide")

        self.history.append({"role": "user", "parts": [{"text": question}]})
        self.history.append({"role": "model", "parts": [{"text": text}]})
        if len(self.history) > 16:
            self.history = self.history[-16:]
        return text

    @staticmethod
    def local_fallback_reply(question: str, snapshot: dict) -> str:
        ql = question.lower()
        stat = snapshot.get("stat")
        v1, i1, t1 = snapshot.get("v1", 0.0), snapshot.get("i1", 0.0), snapshot.get("t1", 25.0)
        v2, i2, t2 = snapshot.get("v2", 0.0), snapshot.get("i2", 0.0), snapshot.get("t2", 25.0)
        s1, s2 = snapshot.get("soc1_fnn", 0.0) * 100.0, snapshot.get("soc2_fnn", 0.0) * 100.0
        cc1, cc2 = snapshot.get("soc1_cc", 0.0) * 100.0, snapshot.get("soc2_cc", 0.0) * 100.0
        c_nom = snapshot.get("c_nom_ah", 2.9)

        if snapshot.get("frames", 0) == 0:
            return (
                "Aucune trame reçue pour le moment. Connectez l'IHM au pont "
                "(127.0.0.1:5001) ou lancez la Démo Sans Réseau."
            )

        if any(k in ql for k in ("alerte", "defaut", "défaut", "cavalier", "protect", "panne", "erreur")):
            if stat is None:
                return (
                    f"Pas de trame $STAT firmware active. Mesures actuelles : "
                    f"C1={v1:.3f} V / {t1:.1f} °C, C2={v2:.3f} V / {t2:.1f} °C."
                )
            msgs = []
            for c in (0, 1):
                mos = "AUTORISÉE" if stat["load"][c] else f"INTERDITE (retirer J{c+1})"
                f_str = decode_alarm_mask(stat["fault"][c])
                w_str = decode_alarm_mask(stat["warn"][c])
                msgs.append(f"• C{c+1} : Décharge {mos} | Défaut : {f_str} | Warn : {w_str}")
            has_fault = (stat["fault"][0] | stat["fault"][1]) != 0
            action = (
                "\nAction : corrigez la cause puis cliquez sur CLEAR pour réarmer."
                if has_fault
                else "\nSystème nominal : aucune coupure active."
            )
            return "\n".join(msgs) + action

        if any(k in ql for k in ("tte", "autonomie", "temps", "reste", "duree", "durée")):
            res = []
            for idx, soc_f, cur in ((1, s1 / 100.0, i1), (2, s2 / 100.0, i2)):
                if abs(cur) > 0.05:
                    mins = (soc_f * c_nom / abs(cur)) * 60.0
                    res.append(f"• Cellule {idx} : ~{mins:.1f} min restantes (à {cur:.2f} A)")
                else:
                    res.append(f"• Cellule {idx} : décharge à l'arrêt (courant {cur:.2f} A)")
            return "Autonomie estimée (TTE) :\n" + "\n".join(res)

        if any(k in ql for k in ("rmse", "coulomb", "ia", "fnn", "compar", "ecart", "écart", "precision")):
            r1, r2 = snapshot.get("rmse1", 0.0), snapshot.get("rmse2", 0.0)
            return (
                f"Comparaison FNN INT8 vs Coulomb Counting :\n"
                f"• C1 : IA={s1:.1f}% vs CC={cc1:.1f}% (Δ={s1-cc1:+.1f}%, RMSE={r1:.2f}%)\n"
                f"• C2 : IA={s2:.1f}% vs CC={cc2:.1f}% (Δ={s2-cc2:+.1f}%, RMSE={r2:.2f}%)"
            )

        return (
            f"État temps réel du pack ({snapshot.get('frames', 0)} trames) :\n"
            f"• Cellule 1 : SOC={s1:.1f}% | {v1:.3f} V | {i1:.3f} A | {t1:.1f} °C\n"
            f"• Cellule 2 : SOC={s2:.1f}% | {v2:.3f} V | {i2:.3f} A | {t2:.1f} °C\n"
            f"Astuce : cliquez sur « ⚙ Clé API » pour activer Gemini IA avec Internet."
        )
