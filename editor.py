"""
ШІ-редактор: одним запитом до Gemini оцінює всі нові новини запуску.

Для кожної новини визначає важливість (1–10), рубрику, тему, чи це повтор уже
опублікованого, і точну назву гри. Далі бот публікує лише найважливіше.
Оцінки зберігаються в state.json, тому ту саму новину двічі не оцінюємо.
"""

import logging
import time

log = logging.getLogger("news-bot")

CHUNK = 40            # новин в одному запиті
MAX_CHUNKS = 3        # запитів за один запуск (решта почекає наступного)
CACHE_TTL = 36 * 3600
SECTIONS = {"games", "music", "movies", "software", "ai"}

PROMPT = """Ти — прискіпливий головний редактор українського Telegram-каналу про відеоігри, важку й \
альтернативну музику, кіно й серіали, софт і штучний інтелект. Канал публікує мало, але тільки справді варте \
уваги. Читач — дорослий геймер (ПК і PlayStation), вокаліст метал-гурту, дизайнер і веброзробник.

Отримуєш JSON-об'єкт: today — сьогоднішня дата, published — що вже вийшло в каналі за останні 48 годин (id, title, topic), \
candidates — нові статті (id, source, title, text). Оціни КОЖНОГО кандидата.

Поля відповіді для кожного кандидата:
- id — id кандидата.
- score — важливість від 1 до 10:
  10 — подія, про яку говоритимуть усі (анонс GTA, смерть легенди, закриття великої студії);
  9 — дуже велика новина: анонс чи дата виходу гучної гри, новий альбом відомого гурту, прорив у ШІ;
  7–8 — вагома новина з конкретним фактом: анонс, трейлер, дата, великий реліз чи оновлення, \
нова модель ШІ або важлива функція популярної програми, новий сингл, альбом чи тур помітного важкого гурту;
  5–6 — звичайна новина, цікава лише вузькому колу;
  1–4 — шум: думки й колонки, інтерв'ю без новини, «зірка розповіла/згадала/відреагувала», огляди, \
підбірки, нагороди від редакцій, підсумки року, гайди, ностальгія, кіберспорт і трансфери, акції, \
біржа й IPO, маловідомі проєкти, реклама, «де дивитися», пояснення фіналів, політика.
  Оцінюй лише НОВУ подію останніх днів. Матеріали про давні події — некрологи й спогади за підсумками року \
(«Those We Lost in 2026», «Remembering…»), річниці, архівні інтерв'ю, рейтинги року — завжди 1–3, хоч яка \
відома людина чи гра. 9–10 буває кілька разів на тиждень, не частіше.
  Будь суворим: у звичайний день 7 і більше отримує приблизно кожна п'ята новина. Клікбейт без факту — не вище 4. \
Новини про українські ігри, студії, гурти та українську локалізацію — на 1 бал вище.
- section — про що новина НАСПРАВДІ, незалежно від сайту: games, music (рок, метал, альтернатива), \
movies (кіно, серіали, анімація), software (програми, ОС, гаджети, залізо, кібербезпека), \
ai (штучний інтелект) або other (усе інше: політика, бізнес, комікси, спорт, попмузика).
- topic — коротка мітка теми латиницею через дефіс: назва гри, фільму, гурту, моделі чи людини \
(avengers-doomsday, gta-6, clint-eastwood). Якщо тема вже є в published — візьми точно ту саму мітку. \
Різні статті навколо однієї події мають однакову мітку.
- dup — id новини з published або іншого кандидата, якщо це ТА САМА подія, навіть іншими словами чи \
іншою мовою; інакше "". Якщо повторюються самі кандидати, основним лиши найповніший, а в решти вкажи його id.
- game — лише для section=games: точна офіційна назва ОДНІЄЇ гри, про яку новина, як у магазині Steam, \
без назви видання. Якщо новина про студію, консоль, кілька ігор або ти не певен — "".

Відповідь — лише JSON-масив об'єктів {"id","score","section","topic","dup","game"}, без пояснень."""


def _valid(out, ids):
    if isinstance(out, dict):
        out = next((v for v in out.values() if isinstance(v, list)), None)
    if not isinstance(out, list):
        raise ValueError("редактор повернув не список")
    rows = {}
    for r in out:
        if not isinstance(r, dict) or str(r.get("id")) not in ids:
            continue
        try:
            score = max(1, min(10, int(float(r.get("score")))))
        except (TypeError, ValueError):
            continue
        rows[str(r["id"])] = {
            "score": score,
            "section": str(r.get("section") or "other").strip().lower(),
            "topic": str(r.get("topic") or "").strip().lower()[:60],
            "dup": str(r.get("dup") or "").strip(),
            "game": str(r.get("game") or "").strip()[:100],
        }
    if len(rows) < len(ids) * 0.6:
        raise ValueError("редактор оцінив не всі новини")
    return rows


def review(candidates, state, ask, summary_of, every=0):
    """
    Додає кожному кандидату c["ed"]. Повертає лише оцінених.
    ask(prompt, payload, validate) — запит до Gemini; summary_of(c) — короткий текст новини.
    every — не питати частіше, ніж раз на стільки секунд, якщо нового мало (бережемо ліміт).
    """
    now = time.time()
    st = state.setdefault("editor", {})
    st.setdefault("since", now)
    st.setdefault("ok_at", now)
    cache = st["items"] = {k: v for k, v in st.get("items", {}).items() if now - v["ts"] < CACHE_TTL}

    unique = {}
    for c in candidates:
        unique.setdefault(c["key"], c)  # та сама стаття може прийти з кількох рубрик
    todo = [c for c in unique.values() if c["key"] not in cache]
    published = [p for p in state.get("post_log", []) if now - p[0] < 48 * 3600][-90:]
    pub_rows, titles = [], {}
    for i, p in enumerate(published):
        extra = p[5] if len(p) > 5 else {}
        pub_rows.append({"id": f"p{i}", "title": p[3], "topic": extra.get("topic", "")})
        titles[f"p{i}"] = p[3]
    # ще не опубліковані, але вже схвалені новини — щоб не схвалити ту саму подію вдруге
    waiting = [c for c in unique.values() if c["key"] in cache and cache[c["key"]]["score"] >= 7][:30]
    for i, c in enumerate(waiting):
        pub_rows.append({"id": f"w{i}", "title": c["title"], "topic": cache[c["key"]]["topic"]})
        titles[f"w{i}"] = c["title"]

    if len(todo) < 15 and now - st.get("asked", 0) < every:
        todo = []
    if todo:
        st["asked"] = now
    error = None
    for n in range(0, min(len(todo), CHUNK * MAX_CHUNKS), CHUNK):
        part = {f"c{n + i}": c for i, c in enumerate(todo[n:n + CHUNK])}
        payload = {
            "today": time.strftime("%Y-%m-%d"),
            "published": pub_rows,
            "candidates": [{"id": i, "source": c["source"], "title": c["title"], "text": summary_of(c)}
                           for i, c in part.items()],
        }
        try:
            rows = ask(PROMPT, payload, lambda out, ids=set(part): _valid(out, ids))
        except Exception as e:  # noqa: BLE001
            error = e
            log.warning("Редактор не відповів: %s", str(e)[:150])
            break
        st["ok_at"] = now
        titles.update({i: c["title"] for i, c in part.items()})
        for i, row in rows.items():
            dup = row.pop("dup")
            row["dup"] = titles.get(dup, "") if dup != i else ""
            row["ts"] = now
            cache[part[i]["key"]] = row
        for i, c in part.items():  # наступна порція має бачити схвалене в цій
            row = cache.get(c["key"])
            if row and row["score"] >= 7:
                pub_rows.append({"id": i, "title": c["title"], "topic": row["topic"]})
        log.info("🧐 Редактор: оцінено %d, з них 7+ — %d", len(rows), sum(r["score"] >= 7 for r in rows.values()))

    done = []
    for c in unique.values():
        if c["key"] in cache:
            c["ed"] = cache[c["key"]]
            done.append(c)
    return done, error
