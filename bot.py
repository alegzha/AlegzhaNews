import re, json, time, requests, botcore as b
ARTS = [
 ("Danganronpa 2x2 studio Spike Chunsoft says it will take 'firm action' against leaked footage and 'spoilers'", "Spike Chunsoft has warned fans that it will take firm action, including legal steps, against anyone who shares leaked footage of Danganronpa 2x2 before its January 14 launch. The remake adds a brand-new scenario with different victims and culprits. The publisher asked players not to post spoilers."),
 ("Kerry King to release new single \"Driving The Nails\" soon", "Former Slayer guitarist Kerry King will release a new single, Driving The Nails, on January 12 via Reigning Phoenix Music. It is the first taste of his second solo album, due later in 2027. The band heads out on a European tour in spring."),
]
KEY = b.GEMINI_API_KEY
print("PROBE key set:", bool(KEY))
r = requests.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": KEY}, timeout=30)
print("PROBE models:", [m["name"][7:] for m in r.json().get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])])
from concurrent.futures import ThreadPoolExecutor
def one(a):
    model, lvl, n = a
    t, x = ARTS[n % 2]
    cfg = {"responseMimeType": "application/json"}
    if lvl: cfg["thinkingConfig"] = {"thinkingLevel": lvl}
    body = {"systemInstruction": {"parts": [{"text": b.GEMINI_REWRITE}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps({"today": "2026-12-28", "title": t, "text": x})}]}], "generationConfig": cfg}
    t0 = time.time()
    try:
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", headers={"x-goog-api-key": KEY}, json=body, timeout=200)
    except Exception as e:
        return f"PROBE {model} {lvl} ERR {type(e).__name__} {time.time()-t0:.0f}s"
    if r.status_code != 200:
        d = re.findall(r'"(?:quotaId|quotaValue|retryDelay|message)": *"([^"]+)"', r.text)
        return f"PROBE {model} {lvl} {r.status_code} {time.time()-t0:.0f}s " + " | ".join(d)[-420:].replace("\\n", " ")
    j = r.json()
    return f"PROBE {model} {lvl} {time.time()-t0:.1f}s {j.get('modelVersion')} " + "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"] if not p.get("thought")).replace("\n", " ")
for rnd in range(3):
    jobs = [("gemini-helium", "low", rnd), ("gemini-helium", "", rnd), ("gemini-4-hydrogen", "low", rnd), ("gemini-3.8-flash", "", rnd),
            ("gemini-3.7-flash", "", rnd), ("gemini-3.6-flash", "", rnd), ("gemini-3.5-flash", "", rnd), ("gemini-flash-latest", "low", rnd), ("gemma-4-31b-it", "", rnd)]
    with ThreadPoolExecutor(9) as ex:
        for out in ex.map(one, jobs): print(out)
    print("PROBE ---"); time.sleep(20)
