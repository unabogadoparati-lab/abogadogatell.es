#!/usr/bin/env python3
"""
Poster de blog automático para AbogadoGatell.es.

Flujo:
  1. Genera el sitio estático (scripts/generate.py).
  2. Detecta los nuevos artículos de blog publicados tras la última corrida
     (se guarda un registro en .posted).
  3. Publica un resumen + enlace en el grupo de Telegram configurado.

Uso:
  python3 scripts/post_telegram.py            # una sola corrida
  python3 scripts/post_telegram.py --dry-run  # sin enviar, solo muestra
"""

import os
import subprocess
import sys
import time
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
SCRIPTS_DIR = Path(__file__).parent
GENERATOR = SCRIPTS_DIR / "generate.py"
POSTED_FILE = BASE_DIR / ".telegram_posted.json"

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_HOME_CHANNEL = os.environ.get("TELEGRAM_HOME_CHANNEL", "641654799")


def load_posted() -> dict:
    if POSTED_FILE.exists():
        try:
            return json.loads(POSTED_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"posted": []}


def save_posted(data: dict):
    POSTED_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def generate_site() -> int:
    print("[1/3] Generando sitio estático...")
    res = subprocess.run([sys.executable, str(GENERATOR)], cwd=str(BASE_DIR))
    return res.returncode


def sorted_posts() -> list:
    """Devuelve los posts de blog ordenados por fecha (más reciente primero)."""
    posts = []
    blog_dir = BASE_DIR / "output" / "blog"
    if not blog_dir.exists():
        return posts
    for html in blog_dir.glob("*.html"):
        # Excluir el índice de blog generado (no es un artículo)
        if html.name == "index.html":
            continue
        # El título del post se extrae del HTML generado. Como no tenemos
        # front matter en el HTML, confiamos en el front matter del .md original.
        md = BASE_DIR / "content" / "blog" / (html.stem + ".md")
        title = ""
        date = ""
        if md.exists():
            raw = md.read_text(encoding="utf-8")
            if raw.startswith("---"):
                parts = raw.split("---", 2)
                if len(parts) >= 3:
                    import yaml
                    meta = yaml.safe_load(parts[1])
                    title = meta.get("title", "")
                    date = meta.get("date", "")
        posts.append({
            "path": html,
            "title": title,
            "date": date,
            "url": "/blog/" + html.stem + ".html",
        })
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


def post_to_telegram(chat_id: str, text: str) -> dict:
    if not TELEGRAM_BOT_TOKEN:
        return {"error": "TELEGRAM_BOT_TOKEN no configurado"}
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    try:
        import requests
        res = requests.post(url, json=payload, timeout=30)
        return {"status": res.status_code, "text": text[:80], "http": res.status_code}
    except ImportError:
        # Fallback sin requests: usa urllib
        import urllib.request
        data = urllib.parse.urlencode(payload).encode()
        req = urllib.request.Request(url, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            return {"status": resp.status, "text": text[:80]}
    except Exception as e:
        return {"error": str(e)}


def main():
    dry_run = "--dry-run" in sys.argv
    if not TELEGRAM_BOT_TOKEN:
        print("ADVERTENCIA: TELEGRAM_BOT_TOKEN no está definido. Solo se mostrará el mensaje.")
        dry_run = True

    # 1. Generar sitio
    code = generate_site()
    if code != 0:
        print(f"Error al generar el sitio (código {code}).")
        sys.exit(code)

    # 2. Determinar posts nuevos
    posts = sorted_posts()
    data = load_posted()
    seen = set(data.get("posted", []))
    new_posts = [p for p in posts if p["url"] not in seen]
    if not new_posts:
        print("No hay nuevos posts desde la última ejecución.")
        return

    # 3. Publicar cada post nuevo
    for p in new_posts:
        url = p["url"]
        title = p["title"] or p["path"].stem
        text = f"📰 Nuevo artículo en AbogadoGatell.es\n\n{title}\n\n[url]{url}[/url]"
        print(f"\nPublicando: {title}")
        if not dry_run:
            result = post_to_telegram(TELEGRAM_HOME_CHANNEL, text)
            print(f"  → {result}")
            if "error" not in result:
                data["posted"].append(url)
                save_posted(data)
        else:
            print(f"  [dry-run] {text}")

    print(f"\nHecho. {len(new_posts)} nuevo(s) post(s) procesado(s).")
    print(f"Registro guardado en {POSTED_FILE}")


if __name__ == "__main__":
    main()
