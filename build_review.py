"""Package the public review tour without server code or databases."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / ".review-deploy"


def build():
    review = OUTPUT / "review"
    review.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "review.css", "review.js"):
        shutil.copyfile(ROOT / "school" / "review" / name, review / name)
    for name in ("icons.js", "campus.png"):
        shutil.copyfile(ROOT / "school" / name, OUTPUT / name)
    config = {
        "redirects": [{"source": "/", "destination": "/review/", "permanent": False}],
        "trailingSlash": True,
        "headers": [{"source": "/(.*)", "headers": [{"key": "X-Robots-Tag", "value": "noindex"}]}],
    }
    (OUTPUT / "vercel.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    build()
