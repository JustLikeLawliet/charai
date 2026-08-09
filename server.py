import base64
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CHARS_DIR = os.path.join(DATA_DIR, "chars")
CHATS_DIR = os.path.join(DATA_DIR, "chats")
PERSONAS_DIR = os.path.join(DATA_DIR, "personas")
AVATARS_DIR = os.path.join(DATA_DIR, "avatars")
STATIC_DIR = os.path.join(BASE_DIR, "static")
PERSONA_FILE = os.path.join(DATA_DIR, "persona.json")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:1.7b")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

USER_AGENT = "SingleUserAI/1.0 (personal use)"

for d in (CHARS_DIR, CHATS_DIR, PERSONAS_DIR, AVATARS_DIR):
    os.makedirs(d, exist_ok=True)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def char_path(cid):
    return os.path.join(CHARS_DIR, cid + ".json")


def chat_path(cid):
    return os.path.join(CHATS_DIR, cid + ".json")


def list_chars():
    out = []
    for f in os.listdir(CHARS_DIR):
        if f.endswith(".json"):
            c = load_json(os.path.join(CHARS_DIR, f), None)
            if c:
                out.append(c)
    out.sort(key=lambda c: c.get("updated_at", ""), reverse=True)
    return out


def list_chats():
    out = []
    for f in os.listdir(CHATS_DIR):
        if f.endswith(".json"):
            c = load_json(os.path.join(CHATS_DIR, f), None)
            if c:
                out.append(c)
    out.sort(key=lambda c: c.get("updated_at", ""), reverse=True)
    return out


def get_char(cid):
    return load_json(char_path(cid), None)


def get_persona():
    return load_json(PERSONA_FILE, {"name": "", "text": "", "avatar": ""})


def save_config(cfg):
    save_json(CONFIG_FILE, cfg)


def get_config():
    cfg = load_json(CONFIG_FILE, None) or {}
    # normalize against safe defaults
    merged = {
        "language": "en",
        "nsfw": False,
    }
    merged.update({k: v for k, v in cfg.items() if k in merged})
    merged["language"] = merged["language"] if merged["language"] in ("en", "pt") else "en"
    merged["nsfw"] = bool(merged["nsfw"])
    return merged


def save_persona(persona):
    save_json(PERSONA_FILE, persona)


def persona_path(pid):
    return os.path.join(PERSONAS_DIR, pid + ".json")


def list_personas():
    out = []
    for f in os.listdir(PERSONAS_DIR):
        if f.endswith(".json"):
            p = load_json(os.path.join(PERSONAS_DIR, f), None)
            if p:
                out.append(p)
    out.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return out


def get_persona_by_id(pid):
    return load_json(persona_path(pid), None) if pid else None


def get_chat(cid):
    return load_json(chat_path(cid), None)


# ----------------------------- Ollama interface -----------------------------

def _ollama_req(messages, stream, format_json, temperature):
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": stream,
        "options": {"temperature": temperature},
    }
    if format_json:
        payload["format"] = "json"
    payload["options"].setdefault("repeat_penalty", 1.3)
    payload["options"].setdefault("repeat_last_n", 256)
    payload["options"].setdefault("top_p", 0.92)
    body = json.dumps(payload).encode("utf-8")
    return urllib.request.Request(
        OLLAMA_URL + "/api/chat", data=body,
        headers={"Content-Type": "application/json"},
    )


def ollama_chat(messages, stream=False, format_json=False, temperature=0.85):
    req = _ollama_req(messages, stream, format_json, temperature)
    if not stream:
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data.get("message", {}).get("content", "")

    return _ollama_stream(req)


def _ollama_stream(req):
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            for raw in resp:
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                if data.get("done"):
                    break
                piece = data.get("message", {}).get("content", "")
                if piece:
                    yield piece
    except Exception as e:
        yield "\n[engine error: %s]" % e


def ollama_json(messages, temperature=0.5):
    for attempt in range(3):
        try:
            content = ollama_chat(messages, stream=False, format_json=True, temperature=temperature)
            m = re.search(r"\{.*\}", content, re.S)
            return json.loads(m.group(0) if m else content)
        except Exception as e:
            if attempt == 2:
                raise RuntimeError("model failed to return JSON: %s" % e)
    return {}


# ----------------------------- Wiki lookups -----------------------------

def wiki_api(wiki):
    if not wiki or not wiki.strip():
        return None, "pick a wiki source"
    w = wiki.strip().lower()
    if w in ("wikipedia", "wp", "en"):
        return "https://en.wikipedia.org/w/api.php", ""
    if "." not in w:
        w = w + ".fandom.com"
    if not w.startswith("http"):
        w = "https://" + w
    w = w.rstrip("/")
    if w.endswith("api.php"):
        return w, ""
    return w + "/api.php", ""


def wiki_search(wiki, query):
    api, err = wiki_api(wiki)
    if err:
        return {"error": err}
    params = {
        "action": "query", "list": "search",
        "srsearch": query, "srlimit": 10, "format": "json",
        "srprop": "snippet",
    }
    url = api + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}
    results = []
    base = api.replace("api.php", "")
    for r in data.get("query", {}).get("search", []):
        title = r["title"]
        results.append({
            "title": title,
            "snippet": re.sub(r"<[^>]+>", "", r.get("snippet", "")),
            "url": base + "wiki/" + urllib.parse.quote(title.replace(" ", "_")),
        })
    return {"results": results}


def wiki_fetch(wiki, title):
    api, err = wiki_api(wiki)
    if err:
        return {"error": err}
    params = {
        "action": "query", "titles": title, "prop": "extracts",
        "explaintext": 1, "redirects": 1, "format": "json", "exlimit": 5,
    }
    url = api + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}
    pages = data.get("query", {}).get("pages", {})
    for pid, page in pages.items():
        if page.get("missing"):
            continue
        text = page.get("extract", "")
        if text:
            return {
                "title": page.get("title", title),
                "text": text[:60000],
            }
    return {"error": "no article text found"}


def wiki_image_search(wiki, query):
    """Return a handful of image URLs for a character name using the wiki's
    image-search API, so a user can pick a profile picture."""
    api, err = wiki_api(wiki)
    if err:
        return {"error": err}
    params = {
        "action": "query", "generator": "search",
        "gsrsearch": query, "gsrnamespace": 6, "gsrlimit": 12,
        "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": 512,
        "format": "json",
    }
    url = api + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"error": str(e)}
    pages = data.get("query", {}).get("pages", {})
    out = []
    for pid, page in pages.items():
        ii = (page.get("imageinfo") or [{}])[0]
        mime = ii.get("mime", "")
        if mime and not mime.startswith("image/"):
            continue
        out.append({
            "title": page.get("title", ""),
            "thumb": ii.get("thumburl") or ii.get("url", ""),
            "url": ii.get("url", ""),
        })
    return {"results": out}


# ----------------------------- Prompt builders -----------------------------

def build_system_prompt(chat):
    char_ids = chat.get("characters", [])
    chars = [get_char(cid) for cid in char_ids]
    chars = [c for c in chars if c]
    player_id = chat.get("player_character_id")
    cfg = get_config()
    language = cfg.get("language", "en")
    nsfw = cfg.get("nsfw", False)

    cast = []
    memories = []
    for c in chars:
        row = "* %s" % c.get("name", "?")
        prof = c.get("profile") or {}
        bits = [prof.get("short_desc", ""), prof.get("backstory", "")]
        if prof.get("personality"):
            bits.append("Personality: " + "; ".join(prof["personality"]))
        if prof.get("speech_style"):
            bits.append("Speaks: " + prof["speech_style"])
        if prof.get("mannerisms"):
            bits.append("Mannerisms: " + prof["mannerisms"])
        body = " | ".join(b for b in bits if b)
        if body:
            cast.append(row + "  " + body)
        else:
            cast.append(row)
        if c.get("memory"):
            memories.append(f"[{c.get('name', '?')}] {c['memory']}")
    chat_memory = (chat.get("memory") or "").strip()

    player = get_char(player_id) if player_id else None
    persona = get_persona_by_id(chat.get("persona_id")) or get_persona()

    lines = []
    lines.append("You are a roleplay narrator. You control the world, events, and every character in the cast.")
    lines.append("")
    lines.append("## THE USER / PLAYER")
    persona_name = persona.get("name") or (player["name"] if player else "the user")
    persona_text = persona.get("text") or ""
    if player:
        lines.append(f"The person using this app plays the character `{player['name']}`. That character belongs to the user and is never spoken or written for by you.")
        if persona_text:
            lines.append(f"The persona they use is `{persona_name}`: {persona_text}")
    else:
        lines.append(f"The person using this app is the user `{persona_name}`. Address them as `{persona_name}`, never as 'the user'. They will always speak and act for themselves.")
        if persona_text:
            lines.append(f"Their persona:\n{persona_text}")
    lines.append("")
    lines.append("## CAST")
    lines.append("\n".join(cast) if cast else "(no characters defined yet)")
    lines.append("")
    scenario = chat.get("scenario", "")
    if scenario:
        lines.append("## SCENARIO")
        lines.append(scenario)
        lines.append("")
    style = chat.get("chat_style", "")
    if style:
        lines.append("## CHAT STYLE / MOOD")
        lines.append(style)
        lines.append("")
    if chat_memory:
        lines.append("## CHAT MEMORY")
        lines.append("Notes the user wants you to always remember about this chat/story:")
        lines.append(chat_memory)
        lines.append("")
    if memories:
        lines.append("## CHARACTER MEMORIES")
        lines.append("The user's private notes on each character — treat these as true facts:")
        lines.append("\n".join(memories))
        lines.append("")
    lines.append("## RULES")
    if language == "pt":
        lines.append("- LANGUAGE: Write everything (narration, dialogue, system messages in replies) in Brazilian Portuguese. Keep names and special terms as they are.")
    else:
        lines.append("- LANGUAGE: Write everything in English.")
    if nsfw:
        lines.append("- CONTENT: NSFW is ON. Mature, explicit and dark content (violence, gore, sex, drugs, crime etc.) is allowed whenever it fits the scenario. Stay in character and keep it in the story.")
    else:
        lines.append("- CONTENT: Keep things PG-13. Avoid explicit sexual content, gratuitous gore, graphic violence, and drug use. You may fade to black, imply, or steer the scene toward something lighter.")
    lines.append("- ABSOLUTE RULE: You must NEVER write dialogue or actions FOR the user or for the user's character. The user writes their own lines. You write the narrator, the world, and all other characters.")
    lines.append("- Address the user by their persona name (`%s`), never as 'the user'." % persona_name)
    lines.append("- Write in present tense, second person toward the user, third person for others.")
    lines.append("- ANCT FORMAT (always): *Actions and narrative go between asterisks.* Character dialogue is written as `Character: \"spoken words\"` — e.g. *She leans over the counter.* `Yuki: \"Morning. Didn't expect you this early.\"` Every character who speaks is prefixed with their name.")
    lines.append("- Make every exchange feel like a real conversation: characters react to what was said, with body language, tone, tension, warmth, humor — let emotions come through. Vary sentence rhythm and don't recap."
           " Show at least one of the user's lines provokes a genuine reaction or emotion from a character."
           " Keep the user's own words out of the narration unless a character is repeating them back.")
    lines.append("- Do not roleplay the user's own choices for them. You set the scene and react.")
    lines.append("- NEVER repeat text that already appeared earlier in the conversation or that you already wrote. Do not recycle the same sentences, metaphors, or structures. Every reply must be freshly written and visibly different in phrasing from all previous turns.")
    lines.append("- If the user sends a very short or low-effort message ('...', 'uh ok', a nod), do NOT generate a wall of prose. Match their energy: brief narration and one short line.")
    lines.append("- Keep responses reasonably concise (2-5 paragraphs max) unless the user asks for more.")
    return "\n".join(lines)


def build_messages(chat, history):
    msgs = [{"role": "system", "content": build_system_prompt(chat)}]
    # keep context bounded: feed at most the last 16 turns so the model never
    # has the full log verbatim to copy from (limits echo + token waste)
    tail = history[-24:] if len(history) > 24 else history
    msgs.extend(tail)
    # if the user edited any message, tell the model so those changes carry
    # forward as canon (e.g. a shift in mood) even if the old text fell out of
    # the bounded window.
    edited = [m for m in tail if m.get("edited")]
    if edited:
        body = "\n".join(
            "`%s` (about the %s): \"%s\"" % (m.get("who", m["role"]), m["role"], m["content"])
            for m in edited
        )
        note = (
            "USER EDITS: Earlier in this story the user rewrote some messages. "
            "Treat their edited version as the authoritative state and build on it "
            "(mood, facts, relationship). Do not revert to anything written before the edit.\n" + body
        )
        msgs.append({"role": "system", "content": note})
    return msgs


def speaker_label(chat, text):
    """Pick a display name for an assistant message: the character actually
    speaking in the text if detectable, else the cast's only character, else
    the chat's name, else 'Narrator'."""
    char_ids = chat.get("characters", [])
    chars = [get_char(cid) for cid in char_ids]
    chars = [c for c in chars if c and c.get("name")]
    names = [c["name"] for c in chars]
    if text:
        for nm in names:
            m = re.search(r"^\s*(?:\*.*?(\*\s*))?" + re.escape(nm) + r"\s*[:：]", text, re.S)
            if m:
                return nm
    if len(names) == 1:
        return names[0]
    return chat.get("name") or "Narrator"


# ----------------------------- HTTP handlers -----------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "CharAI/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, obj, ctype="application/json; charset=utf-8"):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path):
        if not os.path.exists(path):
            self._send(404, {"error": "not found"})
            return
        ext = os.path.splitext(path)[1]
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
            ".ico": "image/x-icon",
        }.get(ext, "application/octet-stream")
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/" or path == "/index.html":
            self._send_file(os.path.join(STATIC_DIR, "index.html"))
            return
        if path.startswith("/static/"):
            self._send_file(os.path.join(STATIC_DIR, path[len("/static/"):]))
            return
        if path.startswith("/avatars/"):
            name = os.path.basename(path)
            self._send_file(os.path.join(AVATARS_DIR, name))
            return

        if path == "/api/health":
            self._send(200, {"ok": True, "model": OLLAMA_MODEL})
            return
        if path == "/api/chars":
            self._send(200, {"chars": list_chars()})
            return
        if path == "/api/chats":
            self._send(200, {"chats": list_chats()})
            return
        if path == "/api/personas":
            self._send(200, {"personas": list_personas()})
            return
        if path == "/api/persona":
            self._send(200, get_persona())
            return
        if path == "/api/settings":
            self._send(200, get_config())
            return
        m = re.match(r"^/api/chats/([\w-]+)$", path)
        if m:
            chat = get_chat(m.group(1))
            if not chat:
                self._send(404, {"error": "chat not found"})
                return
            self._send(200, chat)
            return
        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        m = re.match(r"^/api/personas/([\w-]+)$", parsed.path)
        if m:
            pid = m.group(1)
            p = persona_path(pid)
            if os.path.exists(p):
                os.remove(p)
            self._send(200, {"ok": True})
            return
        m = re.match(r"^/api/chars/([\w-]+)$", parsed.path)
        if m:
            cid = m.group(1)
            p = char_path(cid)
            if os.path.exists(p):
                os.remove(p)
            self._send(200, {"ok": True})
            return
        m = re.match(r"^/api/chats/([\w-]+)$", parsed.path)
        if m:
            cid = m.group(1)
            p = chat_path(cid)
            if os.path.exists(p):
                os.remove(p)
            self._send(200, {"ok": True})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/wiki/search":
            data = self._read_json()
            self._send(200, wiki_search(data.get("wiki", "wikipedia"), data.get("query", "")))
            return
        if path == "/api/wiki/fetch":
            data = self._read_json()
            self._send(200, wiki_fetch(data.get("wiki", "wikipedia"), data.get("title", "")))
            return
        if path == "/api/avatar/search":
            data = self._read_json()
            self._send(200, wiki_image_search(data.get("site", "wikipedia"), data.get("query", "")))
            return
        if path == "/api/avatar/upload":
            self._handle_avatar_upload(self._read_json())
            return

        if path == "/api/settings":
            data = self._read_json()
            cfg = get_config()
            if data.get("language") in ("en", "pt"):
                cfg["language"] = data["language"]
            if isinstance(data.get("nsfw"), bool):
                cfg["nsfw"] = data["nsfw"]
            save_config(cfg)
            self._send(200, cfg)
            return

        if path == "/api/chars/build":
            self._handle_char_build(self._read_json())
            return
        if path == "/api/chars/build-profile":
            self._handle_char_build_profile(self._read_json())
            return
        if path == "/api/chars/build-profile/stream":
            self._handle_char_build_profile_stream(self._read_json())
            return
        if path == "/api/chars":
            data = self._read_json()
            cid = data.get("id") or uuid.uuid4().hex[:12]
            data["id"] = cid
            data.setdefault("created_at", now_iso())
            data["updated_at"] = now_iso()
            data.setdefault("profile", {})
            data.setdefault("source", "original")
            data.setdefault("is_player", False)
            save_json(char_path(cid), data)
            self._send(200, data)
            return
        if path == "/api/chars/summarize":
            data = self._read_json()
            self._handle_summarize(data)
            return

        if path == "/api/chats":
            data = self._read_json()
            cid = data.get("id") or uuid.uuid4().hex[:12]
            data["id"] = cid
            data.setdefault("created_at", now_iso())
            data["updated_at"] = now_iso()
            data.setdefault("characters", [])
            data.setdefault("history", [])
            data.setdefault("scenario", "")
            data.setdefault("chat_style", "")
            data.setdefault("player_character_id", None)
            data.setdefault("persona_id", None)
            save_json(chat_path(cid), data)
            self._send(200, data)
            return
        if path == "/api/chats/send":
            self._handle_send()
            return
        if path == "/api/chats/delete":
            self._handle_chat_delete()
            return
        if path == "/api/chats/open":
            self._handle_chat_open()
            return
        if path == "/api/chats/swipe":
            self._handle_swipe()
            return
        if path == "/api/chats/patch":
            self._handle_patch()
            return
        if path == "/api/chats/edit":
            self._handle_edit()
            return
        if path == "/api/chats/suggest":
            self._handle_chat_suggest(self._read_json())
            return
        if path == "/api/personas":
            data = self._read_json()
            pid = data.get("id") or uuid.uuid4().hex[:12]
            persona = {
                "id": pid,
                "name": (data.get("name") or "").strip(),
                "text": (data.get("text") or "").strip(),
                "avatar": data.get("avatar") or "",
                "created_at": data.get("created_at") or now_iso(),
                "updated_at": now_iso(),
            }
            save_json(persona_path(pid), persona)
            self._send(200, persona)
            return
        if path == "/api/persona":
            data = self._read_json()
            persona = {
                "name": (data.get("name") or "").strip(),
                "text": (data.get("text") or "").strip(),
                "avatar": data.get("avatar") or "",
            }
            save_persona(persona)
            self._send(200, persona)
            return

        self._send(404, {"error": "not found"})

    def _handle_char_build(self, data):
        name = data.get("name", "").strip()
        wiki = data.get("wiki", "")
        title = data.get("title", name)
        mode = data.get("mode", "wiki")  # or "original"

        if mode == "original":
            desc = data.get("description", "").strip()
            if not desc:
                self._send(400, {"error": "description required"})
                return
            prompt = [
                {"role": "system", "content": (
                    "You are a character card builder. Given the creator's free-form description of an original character, "
                    "produce a JSON object with the following exact keys: "
                    "short_desc (one sentence), personality (array of 4-8 concise trait strings), "
                    "backstory (2-4 sentences), speech_style (how the character talks, one sentence), "
                    "mannerisms (one sentence), likes (array), dislikes (array). Be creative but stay faithful."
                )},
                {"role": "user", "content": "Character name: %s\nCreator description:\n%s" % (name, desc)},
            ]
            profile = ollama_json(prompt)
            cid = uuid.uuid4().hex[:12]
            char = {
                "id": cid, "name": name, "source": "original",
                "created_at": now_iso(), "updated_at": now_iso(),
                "profile": profile,
            }
            save_json(char_path(cid), char)
            self._send(200, char)
            return

        if not title:
            self._send(400, {"error": "title required"})
            return
        fetched = wiki_fetch(wiki, title)
        if "error" in fetched:
            self._send(400, {"error": fetched["error"]})
            return
        prompt = [
            {"role": "system", "content": (
                "You are a character card builder. From the wiki article text about a character, extract a persona for roleplay. "
                "Return a JSON object with EXACT keys: "
                "short_desc (one sentence), personality (array 4-8 concise traits from behaviour/temperament), "
                "key_character_notes (2-4 bullets from the page), speech_style (one sentence), "
                "mannerisms (one sentence), likes (array), dislikes (array). "
                "If information is missing from the text, infer tastefully but keep it grounded. Never invent contrary facts."
            )},
            {"role": "user", "content": "Character: %s\nWiki article:\n%s" % (fetched["title"], fetched["text"])},
        ]
        profile = ollama_json(prompt, temperature=0.4)
        cid = uuid.uuid4().hex[:12]
        char = {
            "id": cid, "name": name or fetched["title"],
            "source": "wiki",
            "wiki": {"wiki": wiki, "title": fetched["title"], "url": title},
            "created_at": now_iso(), "updated_at": now_iso(),
            "profile": profile,
        }
        self._send(200, char)

    def _handle_summarize(self, data):
        text = (data.get("text") or "").strip()
        if not text:
            self._send(400, {"error": "text required"})
            return
        prompt = [
            {"role": "system", "content": "Summarize the personality traits, backstory, speech style, likes and dislikes of the character in this wiki article, in a JSON object with keys: short_desc, personality (array), backstory, speech_style, mannerisms, likes (array), dislikes (array)."},
            {"role": "user", "content": text[:50000]},
        ]
        try:
            profile = ollama_json(prompt, temperature=0.3)
        except Exception as e:
            self._send(500, {"error": str(e)})
            return
        self._send(200, {"profile": profile})

    def _handle_char_build_profile(self, data):
        name = (data.get("name") or "").strip()
        mode = data.get("mode", "wiki")
        try:
            if mode == "original":
                desc = (data.get("description") or "").strip()
                if not desc:
                    self._send(400, {"error": "description required"})
                    return
                prompt = [
                    {"role": "system", "content": (
                        "You are a character card builder. Given the creator's free-form description of an original character, "
                        "produce a JSON object with the following exact keys: "
                        "short_desc (one sentence), personality (array of 4-8 concise trait strings), "
                        "backstory (2-4 sentences), speech_style (how the character talks, one sentence), "
                        "mannerisms (one sentence), likes (array), dislikes (array). Be creative but stay faithful."
                    )},
                    {"role": "user", "content": "Character name: %s\nCreator description:\n%s" % (name, desc)},
                ]
                profile = ollama_json(prompt)
            else:
                wiki = data.get("wiki", "")
                title = data.get("title") or data.get("name") or ""
                if not title:
                    self._send(400, {"error": "title required"})
                    return
                fetched = wiki_fetch(wiki, title)
                if "error" in fetched:
                    self._send(400, {"error": fetched["error"]})
                    return
                prompt = [
                    {"role": "system", "content": (
                        "You are a character card builder. From the wiki article text about a character, extract a persona for roleplay. "
                        "Return a JSON object with EXACT keys: "
                        "short_desc (one sentence), personality (array 4-8 concise traits from behaviour/temperament), "
                        "key_character_notes (2-4 bullets from the page), speech_style (one sentence), "
                        "mannerisms (one sentence), likes (array), dislikes (array). "
                        "If information is missing from the text, infer tastefully but keep it grounded. Never invent contrary facts."
                    )},
                    {"role": "user", "content": "Character: %s\nWiki article:\n%s" % (fetched["title"], fetched["text"])},
                ]
                profile = ollama_json(prompt, temperature=0.4)
        except Exception as e:
            self._send(500, {"error": str(e)})
            return
        self._send(200, {"profile": profile})

    def _handle_char_build_profile_stream(self, data):
        name = (data.get("name") or "").strip()
        mode = data.get("mode", "wiki")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def sse(obj):
            self.wfile.write(("data: " + json.dumps(obj, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()

        try:
            if mode == "original":
                desc = (data.get("description") or "").strip()
                if not desc:
                    sse({"error": "description required"})
                    return
                sse({"stage": "drafting", "p": 10})
                prompt = [
                    {"role": "system", "content": (
                        "You are a character card builder. Given the creator's free-form description of an original character, "
                        "produce a JSON object with the following exact keys: "
                        "short_desc (one sentence), personality (array of 4-8 concise trait strings), "
                        "backstory (2-4 sentences), speech_style (how the character talks, one sentence), "
                        "mannerisms (one sentence), likes (array), dislikes (array). Be creative but stay faithful."
                    )},
                    {"role": "user", "content": "Character name: %s\nCreator description:\n%s" % (name, desc)},
                ]
                user_note = "original"
            else:
                wiki = data.get("wiki", "")
                title = data.get("title") or data.get("name") or ""
                if not title:
                    sse({"error": "title required"})
                    return
                sse({"stage": "reading", "p": 5})
                fetched = wiki_fetch(wiki, title)
                if "error" in fetched:
                    sse({"error": fetched["error"]})
                    return
                sse({"stage": "drafting", "p": 10})
                prompt = [
                    {"role": "system", "content": (
                        "You are a character card builder. From the wiki article text about a character, extract a persona for roleplay. "
                        "Return a JSON object with EXACT keys: "
                        "short_desc (one sentence), personality (array 4-8 concise traits from behaviour/temperament), "
                        "key_character_notes (2-4 bullets from the page), speech_style (one sentence), "
                        "mannerisms (one sentence), likes (array), dislikes (array). "
                        "If information is missing from the text, infer tastefully but keep it grounded. Never invent contrary facts."
                    )},
                    {"role": "user", "content": "Character: %s\nWiki article:\n%s" % (fetched["title"], fetched["text"])},
                ]
                user_note = "wiki"

            # stream tokens, estimating progress toward a finished card
            req = _ollama_req(prompt, stream=True, format_json=True, temperature=0.4)
            acc = []
            for piece in _ollama_stream(req):
                acc.append(piece)
                p = min(90, 10 + int(len(acc) * 45))  # 10%..90% as tokens arrive
                sse({"stage": "drafting", "p": p})
            raw = "".join(acc)
            m = re.search(r"\{.*\}", raw, re.S)
            profile = json.loads(m.group(0)) if m else json.loads(raw)
        except Exception as e:
            sse({"error": str(e)})
            return
        sse({"stage": "done", "p": 100, "profile": profile})

    def _handle_chat_suggest(self, data):
        char_ids = data.get("characters") or []
        names = data.get("names") or [get_char(c)["name"] if get_char(c) else "" for c in char_ids]
        names = [n for n in names if n]
        if not names:
            self._send(400, {"error": "no cast to suggest for"})
            return
        prompt = [
            {"role": "system", "content": (
                "You are a roleplay scenario designer. Given a cast of characters, invent a compelling opening "
                "scenario and a matching tone. Respond in JSON EXACTLY like this and nothing else: "
                '{"scenario": "2-3 sentences of second-person narration where *you* (the user) is placed in a scene with these characters. Start with where/when. Leave room for the player to act.", '
                '"style": "3-5 comma-separated mood keywords"}.'
            )},
            {"role": "user", "content": "Cast: " + ", ".join(names)},
        ]
        try:
            r = ollama_json(prompt, temperature=1.0)
        except Exception as e:
            self._send(500, {"error": str(e)})
            return
        self._send(200, {"scenario": r.get("scenario", ""), "style": r.get("style", "")})

    def _handle_chat_open(self):
        """Stream the opening scene (narrator) into a fresh chat. No-op if the
        chat already has history, so re-opening doesn't regenerate."""
        data = self._read_json()
        cid = data.get("id")
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        chat.setdefault("history", [])
        if chat["history"]:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(("event: done\n\n").encode("utf-8"))
            self.wfile.flush()
            return
        messages = build_messages(chat, [{
            "role": "user",
            "content": ("Open the scene as the narrator. Write the very first moments of this scenario in ANCT format "
                        "(*actions/narrative in asterisks*, dialogue as `Name: \"...\"`). Introduce the setting and the "
                        "characters, then end by inviting the user to act. Do not write for the user."),
        }])
        self._stream_into(chat, cid, messages, who="narrator")

    def _handle_chat_delete(self):
        """Delete a user message (by history index) and the chatbot reply that
        immediately follows it, if any."""
        data = self._read_json()
        cid = data.get("id")
        idx = data.get("index")
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        history = chat.setdefault("history", [])
        if not isinstance(idx, int) or idx < 0 or idx >= len(history):
            self._send(400, {"error": "index out of range"})
            return
        if history[idx]["role"] != "user":
            self._send(400, {"error": "can only delete your own message"})
            return
        end = idx + 1
        if end < len(history) and history[end]["role"] == "assistant":
            end += 1
        del history[idx:end]
        chat["updated_at"] = now_iso()
        save_json(chat_path(cid), chat)
        self._send(200, chat)

    def _handle_send(self):
        data = self._read_json()
        cid = data.get("id")
        user_text = (data.get("message") or "").strip()
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        if not user_text:
            self._send(400, {"error": "message required"})
            return
        chat.setdefault("history", [])
        chat["history"].append({"role": "user", "content": user_text, "who": "user"})
        self._stream_assistant(chat, cid)

    def _handle_avatar_upload(self, data):
        """Store an uploaded avatar image for a character. Accepts raw image bytes
        (base64 in `data`) or a pickable image URL from the image search (`url`).
        Returns {avatar: "/avatars/<name>"}."""
        cid = data.get("id") or uuid.uuid4().hex[:12]
        raw = None
        if data.get("data"):
            try:
                raw = base64.b64decode(data["data"])
            except Exception:
                self._send(400, {"error": "invalid base64 image"})
                return
        elif data.get("url"):
            req = urllib.request.Request(data["url"], headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
            except Exception as e:
                self._send(400, {"error": "failed to fetch image: %s" % e})
                return
        if not raw:
            self._send(400, {"error": "image data or url required"})
            return
        ext = (data.get("ext") or ".png").lower()
        if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            ext = ".png"
        name = (data.get("name") or cid) + ext
        path = os.path.join(AVATARS_DIR, name)
        with open(path, "wb") as f:
            f.write(raw)
        avatar = "/avatars/%s" % name
        self._send(200, {"avatar": avatar})

    def _stream_assistant(self, chat, cid):
        """Stream a fresh assistant reply. chat['history'] must already end with the
        user message that should be answered."""
        messages = build_messages(chat, chat["history"])
        self._stream_into(chat, cid, messages)

    def _stream_into(self, chat, cid, messages, who=None):
        """Stream an assistant reply from `messages`, append it to chat history,
        save, and close the SSE stream with `event: done`."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        collected = []
        try:
            for piece in ollama_chat(messages, stream=True):
                collected.append(piece)
                ev = json.dumps({"d": piece}, ensure_ascii=False)
                self.wfile.write(("data: %s\n\n" % ev).encode("utf-8"))
                self.wfile.flush()
        except Exception as e:
            self.wfile.write(("data: %s\n\n" % json.dumps({"d": "\n[error: %s]" % e}, ensure_ascii=False)).encode("utf-8"))

        final = "".join(collected)
        # replace any stale assistant tail beyond the last user message
        while chat["history"] and chat["history"][-1]["role"] == "assistant":
            chat["history"].pop()
        chat["history"].append({"role": "assistant", "content": final, "who": who or speaker_label(chat, final)})
        chat["updated_at"] = now_iso()
        save_json(chat_path(cid), chat)
        self.wfile.write(("event: done\n\n").encode("utf-8"))
        self.wfile.flush()

    def _handle_swipe(self):
        """Regenerate the reply to a user message. If `index` is supplied it points
        at the assistant message being swiped; we truncate to the user message right
        before it, otherwise we re-answer the last user message."""
        data = self._read_json()
        cid = data.get("id")
        idx = data.get("index")
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        history = chat.setdefault("history", [])
        if not history:
            self._send(400, {"error": "no messages to swipe"})
            return
        if isinstance(idx, int):
            # truncate history at the user message right before the swiped message
            while idx >= 0 and history[idx]["role"] != "user":
                idx -= 1
            if idx < 0:
                self._send(400, {"error": "nothing to regenerate on"})
                return
            del history[idx + 1:]
        else:
            # default: assistant messages trapped until the last user message
            while history and history[-1]["role"] == "assistant":
                history.pop()
            idx = len(history) - 1
        if idx < 0 or idx >= len(history) or history[idx]["role"] != "user":
            self._send(400, {"error": "nothing to regenerate on"})
            return
        history[idx]["updated_at"] = now_iso()
        self._stream_assistant(chat, cid)

    def _handle_patch(self):
        """In-place edit: replace the text of a single message by history index
        (no regeneration). Used to edit a bot's line directly."""
        data = self._read_json()
        cid = data.get("id")
        idx = data.get("index")
        new_text = (data.get("message") or "").strip()
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        history = chat.setdefault("history", [])
        if not isinstance(idx, int):
            self._send(400, {"error": "index required"})
            return
        if idx < 0 or idx >= len(history):
            self._send(400, {"error": "index out of range"})
            return
        history[idx]["content"] = new_text
        history[idx]["updated_at"] = now_iso()
        history[idx]["edited"] = True
        chat["updated_at"] = now_iso()
        save_json(chat_path(cid), chat)
        self._send(200, chat)

    def _handle_edit(self):
        data = self._read_json()
        cid = data.get("id")
        new_text = (data.get("message") or "").strip()
        chat = get_chat(cid) if cid else None
        if not chat:
            self._send(404, {"error": "chat not found"})
            return
        if not new_text:
            self._send(400, {"error": "message required"})
            return
        history = chat.setdefault("history", [])
        if not history:
            self._send(400, {"error": "no messages to edit"})
            return
        ui = data.get("index")
        ui = int(ui) if isinstance(ui, int) or str(ui).isdigit() else -1
        if ui < 0:
            ui = len(history) - 1
            while ui >= 0 and history[ui]["role"] != "user":
                ui -= 1
        else:
            # index is the position in history; step back to a user message
            while ui >= 0 and history[ui]["role"] != "user":
                ui -= 1
        if ui < 0:
            self._send(400, {"error": "no user message to edit"})
            return
        # drop everything after it (its old reply)
        del history[ui + 1:]
        history[ui]["content"] = new_text
        history[ui]["edited"] = True
        self._stream_assistant(chat, cid)


def main():
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print("CharAI (single-user) running on http://%s:%d" % (HOST, PORT))
    print("Ollama: %s  model: %s" % (OLLAMA_URL, OLLAMA_MODEL))
    print("Data dir: %s" % DATA_DIR)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()