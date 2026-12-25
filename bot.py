"""python bot.py render | publish | demo"""
import datetime as dt, json, os, subprocess, sys, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont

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
    while d.textlength(s, font=font) > W - 100:
        size -= 4
        font = ImageFont.load_default(size=size)
    d.text((W / 2 + dx, y), s, font=font, fill=color, anchor="mm")

def frame(m, t):
    im = Image.new("RGB", (W, H), (8, 60, 35))
    d = ImageDraw.Draw(im)
    for i in range(-1, 13):  # moving pitch stripes
        y = i * 180 + (t * 60) % 360
        if i % 2 == 0:
            d.rectangle([0, y, W, y + 180], fill=(10, 75, 43))
    slide = int(max(0, 1 - (t % 6)) ** 3 * W)  # each scene slides in
    scene = int(t // 6)
    text(d, 200, m["league"], 56, "yellow")
    if scene == 0:
        text(d, 850, "FULL TIME", 160, dx=slide)
    elif scene == 1:
        text(d, 750, m["home"], 100, dx=-slide)
        text(d, 950, "vs", 70, "yellow")
        text(d, 1150, m["away"], 100, dx=slide)
    else:
        grow = min(1, (t - 12) / 3) if scene == 2 else 1  # score counts up
        text(d, 650, m["home"], 90)
        text(d, 950, f"{round(m['hs'] * grow)} - {round(m['as'] * grow)}", 260, "yellow")
        text(d, 1250, m["away"], 90)
        if scene == 3:
            text(d, 1500, verdict(m), 70, dx=slide)
        if scene == 4:
            text(d, 1500, "Follow for more results", 64, dx=slide)
    d.ellipse([t / SECONDS * (W - 60), 1780, t / SECONDS * (W - 60) + 60, 1840], fill="white")
    return im

def render(m, path):
    path.parent.mkdir(exist_ok=True)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(SECONDS),
        "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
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
