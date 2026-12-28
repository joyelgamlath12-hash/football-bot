"""python bot.py render | publish | demo"""
import array, datetime as dt, difflib, hashlib, json, math, os, subprocess, sys, tempfile, time, unicodedata, wave
from pathlib import Path
import requests
from PIL import Image, ImageColor, ImageDraw, ImageFont

W, H, FPS, SECONDS = 1080, 1920, 24, 30
STATE, PENDING = Path("done.json"), Path("pending.json")

def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}

LEAGUES = {"PL": "eng.1", "PD": "esp.1", "SA": "ita.1", "BL1": "ger.1", "FL1": "fra.1", "CL": "uefa.champions"}

def next_match():
    today = dt.datetime.now(dt.timezone.utc).date()
    wanted = [c.strip() for c in (os.getenv("COMPETITIONS") or os.getenv("COMPETITION") or "PL,PD,SA,BL1,FL1,CL").split(",") if c.strip()]
    done = load()
    found = []
    for comp in wanted:
        try:
            r = requests.get(f"https://api.football-data.org/v4/competitions/{comp}/matches",
                headers={"X-Auth-Token": os.environ["FOOTBALL_TOKEN"]},
                params={"dateFrom": today - dt.timedelta(days=2), "dateTo": today + dt.timedelta(days=1)},
                timeout=30)
            r.raise_for_status()
        except Exception as e:
            print("League skipped:", comp, e)
            time.sleep(7)
            continue
        states = [x["status"] for x in r.json()["matches"]]
        print(comp, "matches:", {k: states.count(k) for k in set(states)})
        for m in r.json()["matches"]:
            if m["status"] == "FINISHED" and not done.get(str(m["id"]), {}).get("complete"):
                score = m["score"]["fullTime"]
                found.append({"id": str(m["id"]), "comp": comp, "league": m["competition"]["name"],
                    "home": m["homeTeam"]["shortName"], "away": m["awayTeam"]["shortName"],
                    "hs": score["home"], "as": score["away"], "date": m["utcDate"],
                    "homeFull": m["homeTeam"]["name"], "awayFull": m["awayTeam"]["name"]})
        time.sleep(7)  # free plan allows about 10 requests a minute
    found.sort(key=lambda x: x["date"])
    return found[0] if found else None

def title(m):
    return f"{m['home']} {m['hs']}-{m['as']} {m['away']} | {m['league']}"[:100]

def verdict(m):
    if m["hs"] == m["as"]:
        return "Points shared!"
    return f"{m['home'] if m['hs'] > m['as'] else m['away']} take the win!"

def text(d, y, s, size, color="white", dx=0):
    font = ImageFont.load_default(size=size)
    while d.textlength(s, font=font) > W - 160:
        size -= 4
        font = ImageFont.load_default(size=size)
    d.text((W / 2 + dx + 4, y + 5), s, font=font, fill=(0, 0, 0), anchor="mm")
    d.text((W / 2 + dx, y), s, font=font, fill=color, anchor="mm")

def colour(name):  # our own colour per team, not the club's branding
    hue = int(hashlib.md5(name.encode()).hexdigest()[:2], 16) * 360 // 256
    return ImageColor.getrgb(f"hsl({hue},70%,45%)")

def card(d, m, team, y, dx):
    d.rounded_rectangle([70 + dx, y - 130, W - 70 + dx, y + 130], 50,
                        fill=colour(m[team]), outline="white", width=5)
    text(d, y, m[team], 96, dx=dx)

GOLD = (255, 205, 60)
BACK = Image.linear_gradient("L").resize((W, H))
BACK = Image.composite(Image.new("RGB", (W, H), (70, 15, 110)),
                       Image.new("RGB", (W, H), (5, 12, 45)), BACK)

def base_frame(m, t):
    im = BACK.copy()
    d = ImageDraw.Draw(im)
    for i in range(-4, 9):  # moving diagonal light beams
        x = i * 320 + (t * 90) % 320
        d.polygon([(x, 0), (x + 70, 0), (x - 500, H), (x - 570, H)], fill=(45, 30, 100))
    slide = int(max(0, 1 - (t % 6) * 1.5) ** 3 * W)
    scene = int(t // 6)
    d.rounded_rectangle([120, 140, W - 120, 270], 65, fill=GOLD)
    f = ImageFont.load_default(size=52)
    d.text((W / 2, 205), m["league"], font=f, fill=(20, 10, 50), anchor="mm")
    if scene == 0:
        pulse = int(12 * math.sin(t * 6))
        text(d, 820, "FULL TIME", 180 + pulse, dx=slide)
        text(d, 1050, "Match result", 70, GOLD, -slide)
    elif scene == 1:
        card(d, m, "home", 700, -slide)
        text(d, 960, "VS", 130, GOLD)
        card(d, m, "away", 1220, slide)
    else:
        grow = min(1, (t - 12) / 3)
        card(d, m, "home", 600, 0)
        text(d, 940, f"{round(m['hs'] * grow)}  -  {round(m['as'] * grow)}", 280, GOLD)
        card(d, m, "away", 1280, 0)
        if scene == 3:
            text(d, 1550, verdict(m), 80, dx=slide)
        if scene == 4:
            text(d, 1550, "Follow for more!", 80, GOLD, slide)
    d.rounded_rectangle([80, 1780, W - 80, 1800], 10, fill=(90, 80, 140))
    d.rounded_rectangle([80, 1780, 100 + (W - 180) * t / SECONDS, 1800], 10, fill=GOLD)
    return im

def plain(name):
    words = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().split()
    return " ".join(w for w in words if w not in ("fc", "afc", "cf"))

def alike(a, b):
    return difflib.SequenceMatcher(None, plain(a), plain(b)).ratio()

def goal_events(m):  # ESPN's unofficial free feed; any problem means no animation
    base = "https://site.api.espn.com/apis/site/v2/sports/soccer/" + LEAGUES[m["comp"]]
    day = m["date"][:10].replace("-", "")
    board = requests.get(base + "/scoreboard", params={"dates": day}, timeout=30).json()
    best, event = 0, None
    for e in board.get("events", []):
        side = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
        score = alike(m["homeFull"], side["home"]["team"]["displayName"]) + \
                alike(m["awayFull"], side["away"]["team"]["displayName"])
        if score > best and int(side["home"]["score"]) == m["hs"] and int(side["away"]["score"]) == m["as"]:
            best, event = score, e
    if best < 1.3:
        raise RuntimeError("match not found on ESPN")
    data = requests.get(base + "/summary", params={"event": event["id"]}, timeout=30).json()
    goals = []
    for k in data.get("keyEvents", []):
        if not k.get("scoringPlay") or k.get("shootout"):
            continue
        people = [p["athlete"]["displayName"] for p in k.get("participants", [])]
        kind = (k.get("type", {}).get("text", "") + " " + k.get("text", "")).lower()
        team = k.get("team", {}).get("displayName", "")
        goals.append({"minute": k.get("clock", {}).get("displayValue", ""),
            "scorer": people[0] if people else "Goal",
            "assist": people[1] if len(people) > 1 else "",
            "team": "home" if alike(m["homeFull"], team) >= alike(m["awayFull"], team) else "away",
            "kind": kind})
    if len(goals) != m["hs"] + m["as"]:
        raise RuntimeError("goal list is incomplete")
    return goals

def how(g):
    k = g["kind"]
    for word, label in (("own goal", "Own goal"), ("penalty", "Penalty"), ("header", "Header"),
                        ("free kick", "Free kick"), ("outside the box", "Long range strike")):
        if word in k:
            return label
    return "Goal"

def point(a, b, p):
    p = max(0, min(1, p))
    return (a[0] + (b[0] - a[0]) * p, a[1] + (b[1] - a[1]) * p)

def dot(d, xy, r, fill):
    d.ellipse([xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r], fill=fill, outline="white", width=4)

def goal_frame(m, g, goals, p):  # p runs 0..1 through one goal
    im = Image.new("RGB", (W, H), (14, 95, 50))
    d = ImageDraw.Draw(im)
    for i in range(0, 10, 2):
        d.rectangle([0, 400 + i * 100, W, 500 + i * 100], fill=(18, 110, 58))
    for box in ([60, 500, 1020, 1400], [230, 500, 850, 920], [390, 500, 690, 650]):
        d.rectangle(box, outline="white", width=6)
    d.rectangle([420, 440, 660, 500], outline="white", width=8)  # goal
    k = g["kind"]
    shooter = [540, 800]
    if "outside the box" in k: shooter = [540, 1060]
    if "six yard" in k or "very close range" in k: shooter = [540, 590]
    if "penalty" in k and "penalty area" not in k: shooter = [540, 780]
    if "left side" in k: shooter[0] = 340
    if "right side" in k: shooter[0] = 740
    target = (450 if "left corner" in k else 630 if "right corner" in k else 540, 465)
    passer = (150 if shooter[0] > 540 else 930, shooter[1] + 180)
    team, other = colour(m[g["team"]]), colour(m["away" if g["team"] == "home" else "home"])
    keeper = point((540, 525), (1080 - target[0], 525), (p - 0.45) * 5)
    for xy in ((420, 700), (660, 720)):
        dot(d, xy, 30, other)
    dot(d, keeper, 34, (40, 40, 40))
    start = passer if g["assist"] else (shooter[0], shooter[1] + 280)
    at = point(start, shooter, (p - 0.1) / 0.1) if p > 0.3 else start
    run = point((shooter[0], shooter[1] + 280), shooter, p / 0.3)
    if g["assist"]:
        dot(d, passer, 34, team)
        ball = point(passer, shooter, (p - 0.15) / 0.2)
    else:
        ball = (run[0], run[1] - 45)
    if p > 0.45:
        ball = point(shooter, target, (p - 0.45) / 0.15)
        d.line([tuple(shooter), ball], fill=GOLD, width=8)
    dot(d, run, 40, team)
    dot(d, ball, 20, "white")
    hs = sum(x["team"] == "home" for x in goals[:goals.index(g) + (p >= 0.6)])
    aw = goals.index(g) + (p >= 0.6) - hs
    text(d, 150, f"{m['home']}  {hs} - {aw}  {m['away']}", 72)
    text(d, 290, f"{g['minute']}  {m[g['team']]}", 64, GOLD)
    if p >= 0.6:
        text(d, 1180, "GOAL!", 220, GOLD)
    text(d, 1510, g["scorer"], 90)
    text(d, 1620, how(g), 60, GOLD)
    if g["assist"]:
        text(d, 1710, "Assist: " + g["assist"], 48)
    text(d, 1850, "Illustration, not match footage", 34, (200, 230, 210))
    return im

def frame(m, t):
    goals = m.get("goals")
    if goals and 3 <= t < 24:
        slot = 21 / len(goals)
        i = min(len(goals) - 1, int((t - 3) / slot))
        return goal_frame(m, goals[i], goals, (t - 3 - i * slot) / slot)
    return base_frame(m, t)

def music(path, rate=44100):  # original beat made here, so no copyright claims
    chords = [(220, 262, 330), (175, 220, 262), (262, 330, 392), (196, 247, 294)]
    out = array.array("h")
    for n in range(rate * SECONDS):
        t = n / rate
        chord = chords[int(t // 2) % 4]
        beat = t % 0.5
        kick = math.sin(2 * math.pi * (50 * beat - 4 * math.exp(-20 * beat))) * math.exp(-9 * beat)
        bass = math.sin(2 * math.pi * chord[0] / 2 * t) * math.exp(-4 * (t % 0.25))
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3
        fade = min(1, t, SECONDS - t)
        out.append(int(32000 * fade * (0.4 * kick + 0.2 * bass + 0.15 * pad)))
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "NONE"))
        w.writeframes(out.tobytes())

def voice(m, path):
    lines = []
    for g in m.get("goals", []):
        note = how(g)
        lines.append(f"{g['scorer']}, {note.lower()}." if note != "Goal" else f"{g['scorer']} scores.")
    if len(lines) > 4:
        lines = ["The scorers: " + ", ".join(g["scorer"] for g in m["goals"]) + "."]
    script = (f"{m['home']} against {m['away']}. {' '.join(lines)} "
              f"Full time: {m['home']} {m['hs']}, {m['away']} {m['as']}. {verdict(m)}")
    try:
        subprocess.run(["edge-tts", "--voice", os.getenv("VOICE") or "en-GB-RyanNeural",
                        "--rate", "+10%", "--text", script, "--write-media", str(path)], check=True, timeout=90)
        return path.stat().st_size > 0
    except Exception as e:
        print("Voiceover skipped:", e)
        return False

def render(m, path):
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        beat, speech = Path(tmp) / "beat.wav", Path(tmp) / "voice.mp3"
        music(beat)
        audio = ["-i", str(beat)]
        mix = "[1:a]volume=0.8[a]"
        if voice(m, speech):
            audio += ["-i", str(speech)]
            mix = ("[1:a]volume=0.3[m];[2:a]adelay=1000:all=1,volume=1.4[v];"
                   "[m][v]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            *audio, "-filter_complex", mix, "-map", "0:v", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100",
            "-t", str(SECONDS), "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
        for i in range(FPS * SECONDS):
            p.stdin.write(frame(m, i / FPS).tobytes())
        p.stdin.close()
        if p.wait():
            sys.exit("ffmpeg failed")

def buffer(query, variables=None):
    r = requests.post("https://api.buffer.com", json={"query": query, "variables": variables},
        headers={"Authorization": f"Bearer {os.environ['BUFFER_KEY']}"}, timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]

def channels():
    for org in buffer("{ account { organizations { id } } }")["account"]["organizations"]:
        q = "query($i: ChannelsInput!) { channels(input: $i) { id service } }"
        yield from buffer(q, {"i": {"organizationId": org["id"]}})["channels"]

def youtube_upload(m):  # direct YouTube Data API upload, no Buffer limit
    r = requests.post("https://oauth2.googleapis.com/token", timeout=60, data={
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"})
    if not r.ok:
        raise RuntimeError("YouTube login failed: " + r.text[:200])
    video = Path(f"docs/{m['id']}.mp4").read_bytes()
    r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos",
        params={"uploadType": "resumable", "part": "snippet,status"}, timeout=60,
        headers={"Authorization": "Bearer " + r.json()["access_token"], "X-Upload-Content-Type": "video/mp4",
                 "X-Upload-Content-Length": str(len(video))},
        json={"snippet": {"title": title(m), "description": title(m) + " #football #shorts", "categoryId": "17"},
              "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}})
    if not r.ok:
        raise RuntimeError("YouTube refused: " + r.text[:300])
    r = requests.put(r.headers["Location"], data=video, headers={"Content-Type": "video/mp4"}, timeout=600)
    if not r.ok:
        raise RuntimeError("YouTube upload failed: " + r.text[:300])
    video_id = r.json()["id"]
    print("Sent: youtube (direct)", r.json()["id"], r.json().get("status", {}).get("privacyStatus"))
    return video_id

def publish():
    m = json.loads(PENDING.read_text())
    url = f"{os.environ['PAGES_URL'].rstrip('/')}/{m['id']}.mp4"
    for _ in range(60):  # wait until GitHub Pages serves the file
        if requests.head(url, timeout=30).status_code == 200:
            break
        time.sleep(10)
    else:
        sys.exit("Video URL not live: " + url)
    done = load()
    rec = done.setdefault(m["id"], {"sent": []})
    meta = {"youtube": {"youtube": {"title": title(m), "categoryId": "17"}},
            "facebook": {"facebook": {"type": "reel"}}, "tiktok": None}
    mutation = """mutation($i: CreatePostInput!) { createPost(input: $i) {
      ... on PostActionSuccess { post { id } } ... on MutationError { message } } }"""
    failed = yt_failed = False
    direct = all(os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if direct and "youtube" not in rec["sent"]:
        try:
            rec["yt"] = youtube_upload(m)
            rec["sent"].append("youtube")
        except Exception as e:
            yt_failed = True  # do not block TikTok/Facebook for later matches
            print("Failed: youtube", e)
    for c in channels():
        s = c["service"]
        if s not in meta or s in rec["sent"] or (s == "youtube" and direct):
            continue
        # Buffer free plan: keep YouTube to one Short per 24 hours
        if s == "youtube" and time.time() - done.get("_youtube_last", 0) < 24.25 * 3600:
            print("YouTube skipped: daily limit")
            continue
        post = {"channelId": c["id"], "text": title(m) + " #football #shorts",
                "schedulingType": "automatic", "mode": "shareNow",
                "assets": [{"video": {"url": url}}]}
        if meta[s]:
            post["metadata"] = meta[s]
        try:
            result = buffer(mutation, {"i": post})["createPost"]
            if "post" not in result:
                raise RuntimeError(result.get("message"))
            rec["sent"].append(s)
            if s == "youtube":
                done["_youtube_last"] = time.time()
            print("Sent:", s)
        except Exception as e:
            failed = True
            print("Failed:", s, e)
    rec["complete"] = not failed and bool(rec["sent"])
    STATE.write_text(json.dumps(done))
    if failed or yt_failed or not rec["sent"]:
        sys.exit(1)

def backfill():  # upload older videos that never really reached YouTube
    if not all(os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")):
        sys.exit("YouTube secrets missing: need YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN")
    done, count = load(), 0
    for key, rec in done.items():
        # 560702 is the one video that Buffer did publish to YouTube
        if key.startswith("_") or key == "560702" or "yt" in rec or not Path(f"docs/{key}.mp4").exists():
            continue
        r = requests.get(f"https://api.football-data.org/v4/matches/{key}",
                         headers={"X-Auth-Token": os.environ["FOOTBALL_TOKEN"]}, timeout=30)
        r.raise_for_status()
        x = r.json()
        score = x["score"]["fullTime"]
        rec["yt"] = youtube_upload({"id": key, "league": x["competition"]["name"],
            "home": x["homeTeam"]["shortName"], "away": x["awayTeam"]["shortName"],
            "hs": score["home"], "as": score["away"]})
        if "youtube" not in rec["sent"]:
            rec["sent"].append("youtube")
        STATE.write_text(json.dumps(done))
        count += 1
        if count == 3:  # a few per run, so the channel is not flooded
            break
        time.sleep(7)
    print("Backfilled:", count)

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "demo":
        render({"league": "Demo League", "home": "Lions", "away": "Eagles", "hs": 2, "as": 1, "goals": [
            {"minute": "12'", "scorer": "A. Silva", "assist": "B. Jones", "team": "home", "kind": "header centre of the box"},
            {"minute": "55'", "scorer": "C. Brown", "assist": "", "team": "away", "kind": "penalty"},
            {"minute": "88'", "scorer": "D. Perera", "assist": "E. Fernando", "team": "home", "kind": "outside the box right corner"}]},
            Path("demo.mp4"))
    elif cmd == "render":
        m = next_match()
        PENDING.unlink(missing_ok=True)
        if m:
            try:
                m["goals"] = goal_events(m)
                print("Goal animation:", len(m["goals"]), "goals")
            except Exception as e:
                print("Goal animation skipped:", e)
            render(m, Path(f"docs/{m['id']}.mp4"))
            PENDING.write_text(json.dumps(m))
            for old in sorted(Path("docs").glob("*.mp4"), key=lambda p: int(p.stem))[:-20]:
                old.unlink()
        else:
            print("No new finished match")
    elif cmd == "backfill":
        backfill()
    elif cmd == "publish":
        publish()
