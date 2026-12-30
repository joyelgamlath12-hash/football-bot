"""python bot.py render | publish | demo"""
import array, datetime as dt, difflib, hashlib, json, math, os, random, subprocess, sys, tempfile, time, unicodedata, wave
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

FOCAL, HORIZON, CAMH = 1500, 640, 4.6

def project(cam, x, y, z):  # metres: x sideways, y up, z distance out from the goal line
    k = FOCAL / max(1.0, cam[1] - z)
    return (W / 2 + (x - cam[0]) * k, HORIZON + (CAMH - y) * k), k

def limb(d, cam, a, b, width, fill):
    (p, k), (q, _) = project(cam, *a), project(cam, *b)
    w = max(2, int(width * k))
    d.line([p, q], fill=fill, width=w)
    for x, y in (p, q):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=fill)

def person(d, cam, x, z, kit, run=0.0, kick=None, jump=0.0, dive=0.0, arms=0.0):
    skin, shorts, boot = (224, 172, 128), (245, 245, 245), (25, 25, 25)
    sh, k = project(cam, x, 0, z)
    d.ellipse([sh[0] - .5 * k, sh[1] - .12 * k, sh[0] + .5 * k, sh[1] + .12 * k], fill=(10, 70, 35))
    lean = dive * 1.45  # radians; a diving keeper tips over sideways
    def at(dx, dy, dz=0.0):
        cy = dy - 0.95
        return (x + dx * math.cos(lean) + cy * math.sin(lean) + dive * 2.2,
                0.95 - dx * math.sin(lean) + cy * math.cos(lean) + jump, z + dz)
    for side in (-1, 1):
        swing = math.sin(run * 9 + (0 if side > 0 else math.pi)) if run else 0.0
        foot_y, foot_z, knee_z = max(0, swing) * .35, -swing * .55, -swing * .25 - .08
        if kick is not None and side > 0:  # -1 backswing to +1 follow through
            foot_y, foot_z, knee_z = .15 + abs(kick) * .5, -kick * .8, -kick * .4
        hip, knee, foot = at(side * .16, .95), at(side * .2, .52 + foot_y * .4, knee_z), at(side * .24, .08 + foot_y, foot_z)
        limb(d, cam, hip, knee, .2, shorts)
        limb(d, cam, knee, foot, .14, skin)
        limb(d, cam, ((knee[0] + foot[0]) / 2, (knee[1] + foot[1]) / 2, (knee[2] + foot[2]) / 2), foot, .15, kit)
        limb(d, cam, foot, (foot[0], foot[1], foot[2] - .2), .15, boot)
    limb(d, cam, at(0, 1.02), at(0, 1.45), .48, kit)
    for side in (-1, 1):
        swing = math.sin(run * 9 + (math.pi if side > 0 else 0)) if run else 0.0
        shoulder = at(side * .26, 1.5)
        elbow = at(side * (.46 + arms * .05), 1.2 + arms * .55, swing * .3)
        hand = at(side * (.54 + arms * .1), .95 + arms * 1.15, swing * .55)
        limb(d, cam, shoulder, elbow, .15, kit)
        limb(d, cam, elbow, hand, .1, skin)
    head, k = project(cam, *at(0, 1.78))
    r = .17 * k
    d.ellipse([head[0] - r, head[1] - r, head[0] + r, head[1] + r], fill=skin)
    d.chord([head[0] - r, head[1] - r, head[0] + r, head[1] + r], 160, 380, fill=(45, 30, 20))

def stadium(cam):
    im = Image.new("RGB", (W, H), (8, 14, 40))
    d = ImageDraw.Draw(im)
    rnd = random.Random(7)
    horizon = int(project(cam, 0, 0, -8)[0][1])
    for _ in range(1500):  # crowd
        x, y = rnd.randrange(W), rnd.randrange(360, horizon - 20)
        d.ellipse([x, y, x + 11, y + 11], fill=(rnd.randrange(60, 230), rnd.randrange(50, 190), rnd.randrange(70, 230)))
    d.rectangle([0, horizon - 24, W, horizon], fill=(20, 20, 30))
    d.rectangle([0, horizon, W, H], fill=(24, 120, 55))
    for z in range(-6, int(cam[1]) - 2, 8):
        d.polygon([project(cam, x, 0, zz)[0] for x, zz in ((-40, z), (40, z), (40, z + 4), (-40, z + 4))], fill=(30, 138, 64))
    def line(*pts):
        d.line([project(cam, x, 0, z)[0] for x, z in pts], fill="white", width=5)
    line((-34, 0), (34, 0))
    for half, depth in ((20.15, 16.5), (9.15, 5.5)):
        if depth < cam[1] - 2:
            line((-half, 0), (-half, depth), (half, depth), (half, 0))
    return im

def net(d, cam):
    for i in range(13):
        x = -3.66 + i * .61
        d.line([project(cam, x, 2.44, 0)[0], project(cam, x, 0, -2)[0]], fill=(170, 180, 200), width=2)
    for j in range(5):
        y, z = 2.44 * (1 - j / 4), -2 * j / 4
        d.line([project(cam, -3.66, y, z)[0], project(cam, 3.66, y, z)[0]], fill=(170, 180, 200), width=2)
    for a_, b_ in (((-3.66, 0, 0), (-3.66, 2.44, 0)), ((3.66, 0, 0), (3.66, 2.44, 0)), ((-3.66, 2.44, 0), (3.66, 2.44, 0))):
        limb(d, cam, a_, b_, .14, "white")

def mix(a, b, p):
    p = max(0.0, min(1.0, p))
    return tuple(u + (v - u) * p for u, v in zip(a, b))

def goal_frame(m, g, goals, p):  # p runs 0..1 through one goal
    k = g["kind"]
    header, penalty = "header" in k, "penalty" in k and "penalty area" not in k
    sz = 11.0
    if "outside the box" in k: sz = 22.0
    if "six yard" in k or "very close range" in k: sz = 5.0
    sx = -6.0 if "left side" in k else 6.0 if "right side" in k else 0.0
    tx = -2.9 if "left corner" in k else 2.9 if "right corner" in k else (-2.2 if sx > 0 else 2.2)
    ty = 1.9 if "top" in k else .35
    side = -1 if sx > 0 else 1
    cam = (sx * .45, sz + 10.5)
    im = stadium(cam)
    d = ImageDraw.Draw(im)
    net(d, cam)
    team = colour(m[g["team"]])
    other = colour(m["away" if g["team"] == "home" else "home"])
    if "own goal" in k:
        team, other = other, team

    start = (sx - side * 1.0, sz + 3.5)
    shooter = mix(start, (sx, sz + .5), p / .45) if not penalty else mix((sx - 1, sz + 3), (sx, sz + .5), (p - .25) / .2)
    passer = (sx + side * 9, sz + 3)
    assisted = bool(g["assist"]) and not penalty
    if assisted:
        if p < .18: ball = (passer[0] - side * .6, .11, passer[1])
        elif p < .45:
            q = (p - .18) / .27
            x, z = mix((passer[0] - side * .6, passer[1]), (sx + .15, sz), q)
            ball = (x, .11 + (1.75 * q + 2 * math.sin(math.pi * q) if header else 0), z)
    elif p < .45:
        ball = (sx + .15, .11, sz) if penalty else (shooter[0] + .2, .11, shooter[1] - .6)
        if header:
            q = p / .45
            x, z = mix((sx + side * 14, sz + 1), (sx + .15, sz), q)
            ball = (x, .5 + 1.25 * q + 3 * math.sin(math.pi * q), z)
    if p >= .45:
        q = (p - .45) / .17
        if q <= 1:
            ball = mix((sx + .15, 1.75 if header else .11, sz), (tx, ty, -1.2), q)
        else:
            ball = mix((tx, ty, -1.2), (tx, .11, -1.3), (q - 1) * 3)

    dive = max(0.0, min(1.0, (p - .47) / .14)) * (1 if tx > 0 else -1) * .9
    actors = [(1.0, lambda: person(d, cam, 0, 1.0, (250, 200, 40), dive=dive, jump=abs(dive) * .2, arms=.3 + abs(dive) * .7))]
    spots = ((-7, 17), (7, 17)) if penalty else ((sx - 3.2, sz - 3.5), (sx + 3.4, sz - 2))
    for x0, z0 in spots:
        x = x0 if penalty else x0 + (sx - x0) * .25 * min(1, p / .5)
        actors.append((z0, lambda x=x, z=z0: person(d, cam, x, z, other, run=0 if penalty or p > .6 else p * 3)))
    if assisted:
        actors.append((passer[1], lambda: person(d, cam, passer[0], passer[1], team,
                       kick=(p - .18) / .07 if .11 < p < .26 else None, run=p * 3 if p <= .11 else 0)))
    kick = None if header or not .38 < p < .56 else (p - .45) / .07
    jump = math.sin(math.pi * (p - .34) / .22) * .75 if header and .34 < p < .56 else 0.0
    if p > .66:  # celebration run
        cx, cz = mix(shooter, (sx - side * 4, sz + 3), (p - .66) / .34)
        actors.append((cz, lambda: person(d, cam, cx, cz, team, run=p * 3, arms=1.0, jump=abs(math.sin(p * 30)) * .15)))
    else:
        moving = p < .38 and (not penalty or p > .25)
        actors.append((shooter[1], lambda: person(d, cam, shooter[0], shooter[1], team,
                       run=p * 3 if moving else 0, kick=kick, jump=jump)))
    bx, by, bz = ball
    def draw_ball():
        (x, y), s_ = project(cam, bx, by, bz)
        r = max(9, .17 * s_)
        d.ellipse([x - r, y - r, x + r, y + r], fill="white", outline=(20, 20, 20), width=3)
        d.regular_polygon((x, y, r * .45), 5, rotation=int(p * 2000) % 360, fill=(30, 30, 30))
    actors.append((bz + .05, draw_ball))
    for _, draw in sorted(actors, key=lambda a_: a_[0]):
        draw()

    hs = sum(x["team"] == "home" for x in goals[:goals.index(g) + (p >= .6)])
    aw = goals.index(g) + (p >= .6) - hs
    text(d, 150, f"{m['home']}  {hs} - {aw}  {m['away']}", 72)
    text(d, 280, f"{g['minute']}  {m[g['team']]}", 64, GOLD)
    if p >= .62:
        text(d, 460, "GOAL!", int(220 + 14 * math.sin(p * 60)), GOLD)
    text(d, 1550, g["scorer"], 90)
    text(d, 1660, how(g), 60, GOLD)
    if g["assist"]:
        text(d, 1750, "Assist: " + g["assist"], 48)
    text(d, 1860, "Illustration, not match footage", 34, (200, 230, 210))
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

def say(line, path):
    try:
        subprocess.run(["edge-tts", "--voice", os.getenv("VOICE") or "en-GB-RyanNeural",
                        "--rate", "+15%", "--pitch", "+4Hz", "--text", line,
                        "--write-media", str(path)], check=True, timeout=90)
        return path.stat().st_size > 0
    except Exception as e:
        print("Voiceover skipped:", e)
        return False

def commentary(m):  # (start second, longest length, line) matched to the animation
    result = f"Full time! {m['home']} {m['hs']}, {m['away']} {m['as']}. {verdict(m)}"
    goals = m.get("goals")
    if not goals:
        return [(1.0, 28.0, f"{m['home']} against {m['away']}. " + result)]
    lines, slot = [(0.2, 2.8, f"{m['home']} against {m['away']}!")], 21 / len(goals)
    for i, g in enumerate(goals):
        note = how(g)
        shout = f"{g['scorer']}! Goal for {m[g['team']]}!"
        if slot >= 5 and note != "Goal":
            shout += f" What a {note.lower()}!" if note != "Own goal" else " It's an own goal!"
        lines.append((3 + i * slot + 0.3, slot - 0.4, shout))
    return lines + [(24.3, 5.6, result)]

def render(m, path):
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        beat, speech = Path(tmp) / "beat.wav", Path(tmp) / "voice.mp3"
        music(beat)
        audio, chains, labels = ["-i", str(beat)], [], ""
        for i, (start, longest, line) in enumerate(commentary(m)):
            clip = Path(tmp) / f"voice{i}.mp3"
            if not say(line, clip):
                continue
            seconds = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "csv=p=0", str(clip)]))
            tempo = min(2.0, max(1.0, seconds / longest))  # never talk over the next goal
            n = len(chains) + 2
            audio += ["-i", str(clip)]
            chains.append(f"[{n}:a]atempo={tempo:.3f},adelay={int(start * 1000)}:all=1,volume=1.5[v{n}]")
            labels += f"[v{n}]"
        mix = "[1:a]volume=0.8[a]"
        if chains:
            mix = (";".join(chains) + f";[1:a]volume=0.25[m];[m]{labels}amix=inputs={len(chains) + 1}"
                   ":duration=first:normalize=0,alimiter=limit=0.95[a]")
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
