"""python bot.py render | publish | demo"""
import array, datetime as dt, hashlib, json, math, os, subprocess, sys, tempfile, time, wave
from pathlib import Path
import requests
from PIL import Image, ImageColor, ImageDraw, ImageFont

W, H, FPS, SECONDS = 1080, 1920, 24, 30
STATE, PENDING = Path("done.json"), Path("pending.json")

def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {}

def next_match():
    today = dt.datetime.now(dt.timezone.utc).date()
    comp = os.getenv("COMPETITION") or "PL"
    r = requests.get(f"https://api.football-data.org/v4/competitions/{comp}/matches",
        headers={"X-Auth-Token": os.environ["FOOTBALL_TOKEN"]},
        params={"dateFrom": today - dt.timedelta(days=2), "dateTo": today + dt.timedelta(days=1)},
        timeout=30)
    r.raise_for_status()
    done = load()
    for m in r.json()["matches"]:
        if m["status"] == "FINISHED" and not done.get(str(m["id"]), {}).get("complete"):
            score = m["score"]["fullTime"]
            return {"id": str(m["id"]), "league": m["competition"]["name"],
                    "home": m["homeTeam"]["shortName"], "away": m["awayTeam"]["shortName"],
                    "hs": score["home"], "as": score["away"]}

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

def frame(m, t):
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
    script = (f"Full time in the {m['league']}. {m['home']} against {m['away']}. "
              f"The final score: {m['home']} {m['hs']}, {m['away']} {m['as']}. "
              f"{verdict(m)} Follow for more results.")
    try:
        subprocess.run(["edge-tts", "--voice", os.getenv("VOICE") or "en-GB-RyanNeural",
                        "--text", script, "--write-media", str(path)], check=True, timeout=90)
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
    failed = False
    for c in channels():
        s = c["service"]
        if s not in meta or s in rec["sent"]:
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
            print("Sent:", s)
        except Exception as e:
            failed = True
            print("Failed:", s, e)
    rec["complete"] = not failed and bool(rec["sent"])
    STATE.write_text(json.dumps(done))
    if failed or not rec["sent"]:
        sys.exit(1)

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "demo":
        render({"league": "Demo League", "home": "Lions", "away": "Eagles", "hs": 3, "as": 1}, Path("demo.mp4"))
    elif cmd == "render":
        m = next_match()
        PENDING.unlink(missing_ok=True)
        if m:
            render(m, Path(f"docs/{m['id']}.mp4"))
            PENDING.write_text(json.dumps(m))
            for old in sorted(Path("docs").glob("*.mp4"), key=lambda p: int(p.stem))[:-20]:
                old.unlink()
        else:
            print("No new finished match")
    elif cmd == "publish":
        publish()
