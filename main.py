import json
import sys
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

BASE = "https://www.roillion.io"
UA = "Mozilla/5.0 (compatible; GitHubActions)"

def make_client():
    return build_opener(HTTPCookieProcessor(CookieJar()))


def api(opener, method, path, body=None):
    data = None
    headers = {
        "User-Agent": UA,
        "Accept": "application/json",
        "Origin": BASE,
        "Referer": BASE + "/",
    }
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            err = json.loads(raw)
        except json.JSONDecodeError:
            err = {"error": raw}
        raise RuntimeError(f"HTTP {e.code} {path}: {err.get('error', err)}") from e
    except URLError as e:
        raise RuntimeError(f"Request failed {path}: {e}") from e


def fetch_daily_questions():
    opener = make_client()
    daily = api(opener, "GET", "/api/daily")
    start = api(opener, "POST", "/api/games", {})

    game_id = start.get("gameId")
    if not game_id:
        raise RuntimeError(f"No gameId in start response: {start}")

    questions = []
    seen = set()
    summary = None

    def add_round(round_obj):
        q = (round_obj or {}).get("question")
        if not q:
            return
        qid = q.get("id")
        if qid in seen:
            return
        seen.add(qid)
        questions.append(
            {
                "number": round_obj.get("number"),
                "id": q.get("id"),
                "text": q.get("text"),
                "category": q.get("category"),
                "maxPoints": q.get("maxPoints"),
                "minPoints": q.get("minPoints"),
            }
        )

    add_round(start.get("round"))

    total = int(start.get("rounds") or daily.get("roundsPerGame") or 20)
    for _ in range(total):
        api(opener, "POST", f"/api/games/{game_id}/answer", {"skip": True})
        nxt = api(opener, "POST", f"/api/games/{game_id}/next", {})
        if "round" in nxt:
            add_round(nxt["round"])
        else:
            summary = nxt.get("summary")
            break

    stats = (summary or {}).get("stats") or {}
    return {
        "day": start.get("day") or daily.get("day"),
        "players": stats.get("players"),
        "average": stats.get("average"),
        "rounds": start.get("rounds") or daily.get("roundsPerGame"),
        "questions": questions,
    }


def load_history(path):
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, list):
        return [entry for entry in data if isinstance(entry, dict)]
    if isinstance(data, dict) and data.get("day"):
        return [data]
    return []


def main():
    out = Path(__file__).with_name("questions.json")
    data = fetch_daily_questions()
    history = load_history(out)
    history = [entry for entry in history if entry.get("day") != data["day"]]
    history.append(data)
    history.sort(key=lambda entry: entry.get("day") or "")
    out.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Saved {len(data['questions'])} questions for {data['day']} to {out} "
        f"(players={data['players']}, average={data['average']}, days={len(history)})"
    )


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, json.JSONDecodeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
