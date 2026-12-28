import re, json, time, requests, botcore as b
ARTS = [
 ("Danganronpa 2x2 studio Spike Chunsoft says it will take 'firm action' against leaked footage and 'spoilers'", "Spike Chunsoft has warned fans that it will take firm action, including legal steps, against anyone who shares leaked footage of Danganronpa 2x2 before its January 14 launch. The remake adds a brand-new scenario with different victims and culprits. The publisher asked players not to post spoilers."),
 ("Kerry King to release new single \"Driving The Nails\" soon", "Former Slayer guitarist Kerry King will release a new single, Driving The Nails, on January 12 via Reigning Phoenix Music. It is the first taste of his second solo album, due later in 2027. The band heads out on a European tour in spring."),
]
KEY = b.GEMINI_API_KEY
print("PROBE key set:", bool(KEY))
r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": KEY}, timeout=30)
print("PROBE models:", [m["name"][7:] for m in r.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])])
for model in ["gemini-helium", "gemini-flash-latest", "gemini-4-hydrogen", "gemma-4-31b-it", "gemini-flash-lite-latest"]:
    for t, x in ARTS:
        t0 = time.time()
        body = {"systemInstruction": {"parts": [{"text": b.GEMINI_REWRITE}]},
                "contents": [{"role": "user", "parts": [{"text": json.dumps({"today": "2026-12-28", "title": t, "text": x})}]}],
                "generationConfig": {"responseMimeType": "application/json"}}
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": KEY}, json=body, timeout=90)
        except Exception as e:
            print("PROBE", model, "ERR", type(e).__name__); continue
        if r.status_code != 200:
            d = re.findall(r'"(?:quotaId|quotaValue|retryDelay|model|message)": *"([^"]+)"', r.text)
            print("PROBE", model, r.status_code, " | ".join(d)[:700].replace("\\n", " "))
        else:
            j = r.json()
            print("PROBE", model, f"{time.time()-t0:.1f}s", j.get("modelVersion"), "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"] if not p.get("thought")).replace("\n", " "))
        time.sleep(3)
