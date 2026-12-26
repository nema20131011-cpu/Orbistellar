"""
GENERIC AUTO-UPDATE LAUNCHER, second generation - copy this into ANY Python game folder.
========================================================================================
What it does, in order:
  1. Reads update_config.json (same folder): the game file and where it lives on GitHub.
  2. Fetches files.json from GitHub: the version, and every file of the game with its
     size and fingerprint (SHA-256). make_release.py in the kit writes that list.
  3. Newer version there: downloads only the files that are new or different into
     update_tmp, checks every one, and only when ALL of them are right puts them in place.
     What it replaces is kept in update_backup until the next update. The game file goes
     last, so an update that was cut off half way simply starts again.
  4. A newer launcher.py comes first and takes over: the launcher updates itself.
  5. Same version: only files that are missing are fetched again.
  6. Starts the game with the same Python.
Offline, not configured, or ANY error: it just starts the version that is there.
It never touches saves/, .bat files, or files that are not in the list.

Start it with --check to compare every file, also when the version is the same.
Setup for a new game: LAUNCHER_PLAN.md in the kit.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "update_config.json")
STAGE = os.path.join(HERE, "update_tmp")
BACKUP = os.path.join(HERE, "update_backup")
LIST = "files.json"
NEVER = {"saves", "update_tmp", "update_backup", ".git"}
TIMEOUT = 10


class Stop(Exception):
    """The update cannot be done now; the text says why."""


def parse_version(text):
    try:
        return tuple(int(p) for p in str(text).strip().lstrip("v").split("."))
    except Exception:
        return (0,)


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def local_version(game_path):
    try:
        with open(game_path, "r", encoding="utf-8") as f:
            m = re.search(r'\bVERSION\s*=\s*"([^"]+)"', f.read())
        return m.group(1) if m else "0.0.0"
    except Exception:
        return "0.0.0"


def size_text(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{max(1, round(n / 1e3))} KB"


def fingerprint(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def good(path, size, sha):
    try:
        return os.path.getsize(path) == size and fingerprint(path) == sha
    except OSError:
        return False


def fetch(url, most):
    # Never more than expected, whatever the other side sends.
    req = urllib.request.Request(url, headers={"User-Agent": "GenericGameLauncher"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = bytearray()
        while True:
            part = resp.read(1 << 16)
            if not part:
                return bytes(data)
            data += part
            if len(data) > most:
                raise ValueError("more data than expected")


def base_url(cfg):
    # The folder on GitHub that holds version.txt also holds everything else.
    url = str(cfg.get("version_url", "")).strip()
    if not url or "YOUR_USERNAME" in url or "YOUR_REPO" in url:
        return None
    return url.rsplit("/", 1)[0]


def place(rel):
    # Where a file of the list belongs. Anything that could leave the game folder
    # or reach the player's own files stops the whole update.
    parts = str(rel).split("/")
    for p in parts:
        if not p or p != p.rstrip(" .") or re.search(r'[\\:*?"<>|\x00-\x1f]', p):
            raise Stop(f"the list has a strange file name ({rel!r})")
    if parts[0].lower() in NEVER or parts[-1].lower().endswith((".bat", ".cmd")):
        raise Stop(f"the list wants to change {rel}, which updates never touch")
    dest = os.path.join(HERE, *parts)
    if os.path.commonpath([os.path.realpath(dest), os.path.realpath(HERE)]) != os.path.realpath(HERE):
        raise Stop(f"{rel} is outside the game folder")
    return dest


def fetch_list(base):
    q = json.loads(fetch(f"{base}/{LIST}?{int(time.time())}", 5_000_000))
    files = {}
    for rel, (size, sha) in q["files"].items():
        place(rel)
        if not (isinstance(size, int) and size >= 0 and re.fullmatch(r"[0-9a-f]{64}", sha)):
            raise Stop("the list of files is damaged")
        files[rel] = (size, sha)
    return str(q["version"]).strip(), files, dict(q.get("packages") or {})


def download(base, files, wanted):
    # Everything goes to update_tmp first. What is already there and right is kept,
    # so a broken connection does not mean starting from zero.
    todo = [r for r in wanted if not good(os.path.join(STAGE, *r.split("/")), *files[r])]
    if todo:
        print(f"Downloading {len(todo)} file{'s' if len(todo) != 1 else ''}, {size_text(sum(files[r][0] for r in todo))}:")
    for rel in todo:
        size, sha = files[rel]
        print(f"  {rel} ({size_text(size)})")
        for attempt in (1, 2, 3):
            try:
                data = fetch(f"{base}/{urllib.parse.quote(rel)}?{sha[:16]}", size)
                if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                    raise ValueError("it arrived damaged or is not the newest one yet")
                break
            except Exception as exc:
                if attempt == 3:
                    raise Stop(f"{rel} could not be downloaded: {exc}")
                time.sleep(attempt)
        path = os.path.join(STAGE, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def replace(src, dest):
    for attempt in range(6):                               # a virus scanner may hold a new file for a moment
        try:
            return os.replace(src, dest)
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(.3)


def put_in_place(wanted, last, fresh=True):
    # All or nothing: if one file cannot be replaced, the ones before it go back.
    order = sorted(wanted, key=lambda r: (r == last, r))
    if fresh and any(os.path.exists(place(r)) for r in order):
        shutil.rmtree(BACKUP, ignore_errors=True)
    done = []
    try:
        for rel in order:
            dest, old = place(rel), os.path.join(BACKUP, *rel.split("/"))
            had = os.path.exists(dest)
            if had:
                os.makedirs(os.path.dirname(old), exist_ok=True)
                shutil.copy2(dest, old)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            replace(os.path.join(STAGE, *rel.split("/")), dest)
            done.append((dest, old, had))
    except Exception as exc:
        for dest, old, had in reversed(done):
            try:
                if had:
                    shutil.copy2(old, dest + ".tmp")
                    replace(dest + ".tmp", dest)
                else:
                    os.remove(dest)
            except OSError:
                pass
        raise Stop(f"{rel} could not be replaced ({exc}). Is the game still open?")


def check_game(cfg, game_file, version):
    # The same checks as ever: big enough, really this game, really this version, and Python can read it.
    with open(os.path.join(STAGE, *game_file.split("/")), "rb") as f:
        code = f.read().decode("utf-8")
    marker = str(cfg.get("required_marker", "VERSION")).strip() or "VERSION"
    if len(code) < int(cfg.get("min_size_bytes", 2000) or 2000) or marker not in code:
        raise Stop("the new game file does not look like this game")
    if f'VERSION = "{version}"' not in code:
        raise Stop("the new game file has another version number than the list")
    try:
        compile(code, game_file, "exec", dont_inherit=True)
    except SyntaxError as exc:
        raise Stop(f"your Python {sys.version_info[0]}.{sys.version_info[1]} is too old for the new version ({exc.msg}). A newer one is on python.org")


def add_packages(packages):
    # Python packages the game needs: {"name to import": "name to install"}.
    for name, pip_name in packages.items():
        if not re.fullmatch(r"[A-Za-z0-9_.]+", str(name)) or not re.fullmatch(r"[A-Za-z0-9._-]+([<>=~!]=?[0-9.]+)?", str(pip_name)):
            raise Stop("the list of packages is damaged")
        if importlib.util.find_spec(name) is None:
            print(f"Installing {pip_name}, which the game needs. This happens once.")
            if subprocess.call([sys.executable, "-m", "pip", "install", pip_name]) != 0:
                raise Stop(f"{pip_name} could not be installed")
            importlib.invalidate_caches()


def new_launcher_works():
    # A launcher that does not start could never repair itself, so it has to prove that it runs.
    path = os.path.join(STAGE, "launcher.py")
    try:
        r = subprocess.run([sys.executable, path, "--works"], capture_output=True, text=True, timeout=30)
        return r.returncode == 0 and "launcher works" in r.stdout
    except Exception:
        return False


def check_and_update(cfg, everything=False, again=False):
    """Returns True when a newer launcher has been installed and should take over."""
    game_file = str(cfg.get("game_file", "")).strip()
    base = base_url(cfg)
    if not base:
        print("Update check not configured yet (edit update_config.json) - starting current version.")
        return False
    current = local_version(os.path.join(HERE, game_file))
    print(f"Current version: {current}. Looking for a newer one...")
    try:
        latest, files, packages = fetch_list(base)
    except Stop:
        raise
    except Exception as exc:
        print(f"Could not check for updates ({exc}) - starting current version.")
        return False
    newer, same = parse_version(latest) > parse_version(current), parse_version(latest) == parse_version(current)
    if not newer and not same:
        print("You have the latest version.")
        return False
    if game_file not in files:
        raise Stop("the list does not contain the game")
    everything = everything or newer
    wanted = [r for r, q in files.items() if (not good(place(r), *q) if everything else not os.path.exists(place(r)))]
    if "launcher.py" in wanted and not again:
        download(base, files, ["launcher.py"])
        if new_launcher_works():
            put_in_place(["launcher.py"], "launcher.py")
            print("The launcher has updated itself.")
            return True
        print("The new launcher does not run on this PC, so the old one stays.")
    wanted = [r for r in wanted if r != "launcher.py"]
    if newer:
        print(f"Update found: {latest}")
    elif wanted:
        print("Some files are missing or damaged.")
    add_packages(packages)
    if wanted:
        download(base, files, wanted)
        if game_file in wanted:
            check_game(cfg, game_file, latest)
        put_in_place(wanted, game_file, fresh=not again)
        print(f"Updated to {latest}." if newer else "All files are complete again.")
    else:
        print("You have the latest version.")
    shutil.rmtree(STAGE, ignore_errors=True)
    return False


def main(args):
    if "--works" in args:
        print("launcher works")
        return 0
    cfg = load_config()
    if cfg is None:
        print("No update_config.json found next to launcher.py - cannot tell which game to launch.")
        return 1
    game_file = str(cfg.get("game_file", "")).strip()
    game_path = os.path.join(HERE, game_file) if game_file else ""
    if not game_file or not os.path.exists(game_path):
        print(f"Game file not found: {game_file!r} - check game_file in update_config.json.")
        return 1
    try:
        if check_and_update(cfg, "--check" in args, "--again" in args):
            return subprocess.call([sys.executable, os.path.abspath(__file__), "--again"] + [a for a in args if a == "--check"], cwd=HERE)
    except Stop as exc:
        print(f"No update this time: {exc}.")
        print("Nothing was changed. The next start tries again.")
    except Exception as exc:
        print(f"No update this time ({type(exc).__name__}: {exc}).")
    print(f"Starting {game_file}...", flush=True)
    return subprocess.call([sys.executable, game_path], cwd=HERE)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
