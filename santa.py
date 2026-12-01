#!/usr/bin/env python3
"""
Secret Santa 🎅 — draw names and email everyone a festive mini-game that
reveals who they're buying for.

    uv run santa.py preview          # see the email + game with sample names
    uv run santa.py test you@x.com   # send yourself a sample email (sample names)
    uv run santa.py send             # draw names (once) and email everybody
    uv run santa.py resend NAME      # re-send one person's email (same draw)

Nobody — including you — gets to see the draw. It's stored scrambled in
draw.sealed so a crash halfway through (or a lost email) never forces a re-draw.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import html
import json
import os
import secrets
import smtplib
import ssl
import sys
import tomllib
import webbrowser
from datetime import datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.toml"
GAME = HERE / "docs" / "index.html"
DRAW_FILE = HERE / "draw.sealed"
PREVIEW_DIR = HERE / "preview"
KEY = b"ho-ho-ho-merry-christmas"  # must match KEY in docs/index.html
SAMPLE_GIVER, SAMPLE_RECEIVER = "Jingles", "Mrs. Claus"


def die(msg: str) -> None:
    sys.exit(f"❌ {msg}")


# ---------------------------------------------------------------- config

def load_config(path: Path) -> dict:
    if not path.exists():
        die(f"Can't find {path.name}.")
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    cfg.setdefault("event", {})
    cfg.setdefault("email", {})
    people = cfg.get("participants") or []
    if len(people) < 2:
        die("Add at least 2 [[participants]] to config.toml.")

    seen = set()
    for p in people:
        p["name"] = str(p.get("name", "")).strip()
        p["email"] = str(p.get("email", "")).strip()
        p["avoid"] = [str(a).strip() for a in p.get("avoid", [])]
        if not p["name"] or "@" not in p["email"]:
            die(f"Every participant needs a name and an email address (problem: {p}).")
        if p["name"].lower() in seen:
            die(f"Two participants are both called {p['name']!r} — names must be unique.")
        seen.add(p["name"].lower())

    names = {p["name"] for p in people}
    for p in people:
        for a in p["avoid"]:
            if a not in names:
                die(f"{p['name']} has avoid = [{a!r}], but nobody is called {a!r}.")
    return cfg


def game_url(cfg: dict) -> str:
    url = str(cfg["email"].get("game_url", "")).strip()
    if not url.startswith(("https://", "http://")):
        die("Set [email].game_url in config.toml to where docs/index.html is hosted "
            "(see README.md → Hosting the game).")
    return url.split("#")[0]


# ---------------------------------------------------------------- the draw

def draw_names(people: list[dict]) -> dict[str, str]:
    """Uniformly random assignment: nobody gets themselves and 'avoid' rules hold."""
    rng = secrets.SystemRandom()
    givers = [p["name"] for p in people]
    avoid = {p["name"]: set(p["avoid"]) for p in people}
    for _ in range(200_000):
        receivers = givers[:]
        rng.shuffle(receivers)
        if all(g != r and r not in avoid[g] for g, r in zip(givers, receivers)):
            return dict(zip(givers, receivers))
    die("Couldn't find a valid draw — the 'avoid' rules leave no possible arrangement.")


def scramble(data: bytes) -> bytes:
    return bytes(b ^ KEY[i % len(KEY)] for i, b in enumerate(data))


def encode(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(scramble(raw)).decode().rstrip("=")


def decode(text: str):
    text = text.strip()
    return json.loads(scramble(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))))


def load_state() -> dict | None:
    if not DRAW_FILE.exists():
        return None
    blob = [ln for ln in DRAW_FILE.read_text().splitlines() if ln and not ln.startswith("#")]
    return decode(blob[0])


def save_state(state: dict) -> None:
    DRAW_FILE.write_text(
        "# Sealed Secret Santa draw — no peeking! 🎅\n"
        "# Delete this file only if you want to start over with a brand-new draw.\n"
        + encode(state) + "\n"
    )


def token_for(giver: str, receiver: str, event: dict, sample: bool = False) -> str:
    payload = {"g": giver, "r": receiver, "t": event.get("title", ""), "d": event.get("date", ""),
               "b": event.get("budget", ""), "n": event.get("note", "")}
    payload = {k: str(v) for k, v in payload.items() if v}
    if sample:
        payload["x"] = 1
    return encode(payload)


# ---------------------------------------------------------------- the email

EMAIL_HTML = Template("""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>Your Secret Santa mission</title>
</head>
<body style="margin:0;padding:0;background:#0b1730;-webkit-text-size-adjust:100%;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">The elves have wrapped up your Secret Santa assignment. Only you can open it&hellip; &#127873;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#0b1730" style="background:#0b1730;">
<tr><td align="center" style="padding:26px 12px 34px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:540px;">
    <tr><td align="center" style="padding:0 0 10px;font-size:26px;line-height:1;letter-spacing:10px;">&#10052;&#65039;&#127876;&#10052;&#65039;</td></tr>
    <tr><td align="center" style="padding:0 0 18px;font-family:Georgia,'Times New Roman',serif;font-size:12px;letter-spacing:4px;text-transform:uppercase;color:#f4c24d;">&#10022; $title &#10022;</td></tr>
    <tr><td bgcolor="#fffaf0" style="background:#fffaf0;border-radius:22px;border:3px solid #e9c46a;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr><td align="center" style="padding:30px 0 0;font-size:52px;line-height:1;">&#127877;</td></tr>
        <tr><td align="center" style="padding:14px 24px 0;font-family:Georgia,'Times New Roman',serif;font-size:32px;line-height:1.15;font-weight:bold;color:#a3111f;">Ho ho ho, $name!</td></tr>
        <tr><td align="center" style="padding:16px 30px 0;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:17px;line-height:1.6;color:#3a2418;">
          The elves have finished drawing names, and your Secret Santa assignment has been sealed inside a magical present &mdash; wrapped <em>extra</em> tight, just for you.
        </td></tr>
        <tr><td align="center" style="padding:26px 20px 4px;">
          <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
            <td align="center" bgcolor="#c1121f" style="border-radius:999px;background:#c1121f;">
              <a href="$link" target="_blank" style="display:inline-block;padding:17px 34px;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:19px;font-weight:bold;color:#ffffff;text-decoration:none;border-radius:999px;border:2px solid #e9c46a;">&#127873;&nbsp; Unwrap your present</a>
            </td>
          </tr></table>
        </td></tr>
        <tr><td align="center" style="padding:10px 24px 0;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:13px;color:#8a6a45;">Turn your sound on for extra magic &#128276;</td></tr>
        $details
        <tr><td align="center" style="padding:24px 30px 30px;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:14px;line-height:1.5;color:#8a6a45;">
          &#129323; Psst&hellip; don't forward this email &mdash; the present inside is for your eyes only.
        </td></tr>
      </table>
    </td></tr>
    <tr><td align="center" style="padding:20px 10px 0;font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:12px;line-height:1.5;color:#8fa3c8;">
      Sent with love (and a sprinkle of elf magic) from the North Pole &#10052;&#65039;<br>
      Button not working? Copy this link into your browser:<br>
      <a href="$link" style="color:#8fa3c8;word-break:break-all;">$link</a>
    </td></tr>
  </table>
</td></tr>
</table>
</body>
</html>
""")

CHIP = ('<td style="padding:8px 14px;background:#ffffff;border:1px solid #ecd9a8;border-radius:999px;'
        'font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:14px;color:#5a3a24;white-space:nowrap;">'
        '$emoji <strong style="color:#b8862b;">$label</strong> $value</td>')


def render_html(name: str, event: dict, link: str) -> str:
    e = lambda v: html.escape(str(v), quote=True)  # noqa: E731
    chips = [Template(CHIP).substitute(emoji=emoji, label=label, value=e(event[key]))
             for key, emoji, label in (("date", "&#128197;", "When"), ("budget", "&#128176;", "Budget"))
             if event.get(key)]
    details = ""
    if chips:
        details += ('<tr><td align="center" style="padding:24px 16px 0;"><table role="presentation" cellpadding="0" '
                    'cellspacing="0" border="0"><tr>' + '<td width="8"></td>'.join(chips) + "</tr></table></td></tr>")
    if event.get("note"):
        details += ('<tr><td align="center" style="padding:14px 30px 0;font-family:Georgia,serif;font-style:italic;'
                    f'font-size:16px;line-height:1.5;color:#6b4a30;">&ldquo;{e(event["note"])}&rdquo;</td></tr>')
    return EMAIL_HTML.substitute(name=e(name), title=e(event.get("title") or "Secret Santa"),
                                 link=e(link), details=details)


def render_text(name: str, event: dict, link: str) -> str:
    lines = [f"Ho ho ho, {name}!", "",
             "The elves have finished drawing names, and your Secret Santa assignment has been",
             "sealed inside a magical present — wrapped extra tight, just for you.", "",
             f"🎁 Unwrap it here: {link}", ""]
    if event.get("date"):
        lines.append(f"📅 When: {event['date']}")
    if event.get("budget"):
        lines.append(f"💰 Budget: {event['budget']}")
    if event.get("note"):
        lines += ["", f"“{event['note']}”"]
    lines += ["", "🤫 Psst… don't forward this email — the present inside is for your eyes only."]
    return "\n".join(lines)


def build_message(cfg: dict, name: str, email: str, link: str, subject_prefix: str = "") -> EmailMessage:
    ev, em = cfg["event"], cfg["email"]
    sender = str(em.get("username", "")).strip()
    msg = EmailMessage()
    msg["Subject"] = f"{subject_prefix}🎅 {name}, your Secret Santa mission has arrived!"
    msg["From"] = Address(em.get("from_name") or "Santa's Workshop", addr_spec=sender)
    msg["To"] = Address(name, addr_spec=email)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] or None)
    msg.set_content(render_text(name, ev, link))
    msg.add_alternative(render_html(name, ev, link), subtype="html")
    return msg


# ---------------------------------------------------------------- sending

def connect(cfg: dict) -> smtplib.SMTP:
    em = cfg["email"]
    user = str(em.get("username", "")).strip()
    if "@" not in user:
        die("Set [email].username in config.toml to the address you're sending from.")
    host = em.get("smtp_host", "smtp.gmail.com")
    port = int(em.get("smtp_port", 587))
    password = os.environ.get("SANTA_SMTP_PASSWORD") or getpass.getpass(f"🔑 App password for {user}: ")
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls(context=ctx)
    try:
        server.login(user, password)
    except smtplib.SMTPAuthenticationError:
        server.quit()
        die("Login failed. For Gmail you need an App Password (not your normal password): "
            "https://myaccount.google.com/apppasswords — it requires 2-Step Verification.")
    return server


def find_person(cfg: dict, name: str) -> dict:
    for p in cfg["participants"]:
        if p["name"].lower() == name.strip().lower():
            return p
    die(f"No participant called {name!r}. Names: {', '.join(p['name'] for p in cfg['participants'])}")


def confirm(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


# ---------------------------------------------------------------- commands

def cmd_preview(cfg: dict, args) -> None:
    PREVIEW_DIR.mkdir(exist_ok=True)
    token = token_for(SAMPLE_GIVER, SAMPLE_RECEIVER, cfg["event"], sample=True)
    link = GAME.as_uri() + "#" + token
    out = PREVIEW_DIR / "email.html"
    out.write_text(render_html(SAMPLE_GIVER, cfg["event"], link), encoding="utf-8")
    print(f"📨 Sample email: {out}\n🎮 Sample game:  {link}")
    print(f"   (uses the sample names {SAMPLE_GIVER} → {SAMPLE_RECEIVER}, so nothing is spoiled)")
    if not args.no_open:
        webbrowser.open(out.as_uri())


def cmd_test(cfg: dict, args) -> None:
    token = token_for(SAMPLE_GIVER, SAMPLE_RECEIVER, cfg["event"], sample=True)
    msg = build_message(cfg, SAMPLE_GIVER, args.to, f"{game_url(cfg)}#{token}", subject_prefix="[TEST] ")
    with connect(cfg) as server:
        server.send_message(msg)
    print(f"✉️  Test email sent to {args.to} (sample names {SAMPLE_GIVER} → {SAMPLE_RECEIVER}).")


def cmd_send(cfg: dict, args) -> None:
    people = cfg["participants"]
    url = game_url(cfg)
    state = load_state()
    if state and sorted(state["draw"]) != sorted(p["name"] for p in people):
        die("The participant names changed since names were drawn. If you really want a fresh draw, "
            "delete draw.sealed and run send again (anyone already emailed will get a new assignment).")

    pending = [p for p in people if not state or p["name"] not in state["sent"]]
    if not pending:
        print("🎄 Everyone already has their email. Use `resend NAME` to send one again.")
        return

    print(f"About to email {len(pending)} people (game: {url}):")
    for p in pending:
        print(f"   • {p['name']:<16} {p['email']}")
    if args.dry_run:
        print("Dry run — nothing drawn, nothing sent.")
        return
    if not args.yes and not confirm("Send now?"):
        print("Okay, nothing sent.")
        return

    if state is None:
        state = {"created": datetime.now().isoformat(timespec="seconds"), "draw": draw_names(people), "sent": []}
        save_state(state)
        print(f"🎲 Names drawn and sealed in {DRAW_FILE.name} (no peeking!)")

    with connect(cfg) as server:
        for p in pending:
            token = token_for(p["name"], state["draw"][p["name"]], cfg["event"])
            server.send_message(build_message(cfg, p["name"], p["email"], f"{url}#{token}"))
            state["sent"].append(p["name"])
            save_state(state)
            print(f"   ✉️  sent to {p['name']}")
    print("🎄 All done — every elf has their mission!")


def cmd_resend(cfg: dict, args) -> None:
    person = find_person(cfg, args.name)
    state = load_state()
    if not state:
        die("Names haven't been drawn yet — run `send` first.")
    if person["name"] not in state["draw"]:
        die(f"{person['name']} wasn't part of the original draw.")
    token = token_for(person["name"], state["draw"][person["name"]], cfg["event"])
    with connect(cfg) as server:
        server.send_message(build_message(cfg, person["name"], person["email"], f"{game_url(cfg)}#{token}"))
    if person["name"] not in state["sent"]:
        state["sent"].append(person["name"])
        save_state(state)
    print(f"✉️  Re-sent {person['name']}'s mission to {person['email']}.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Secret Santa with a festive reveal game 🎅")
    ap.add_argument("--config", type=Path, default=CONFIG, help="path to config.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview", help="open a sample email + game in your browser (sample names)")
    p.add_argument("--no-open", action="store_true", help="just write the files")
    p = sub.add_parser("test", help="send yourself a sample email (sample names)")
    p.add_argument("to", help="where to send the test email")
    p = sub.add_parser("send", help="draw names (once) and email everyone who hasn't been emailed yet")
    p.add_argument("--dry-run", action="store_true", help="show who would be emailed; draw and send nothing")
    p.add_argument("-y", "--yes", action="store_true", help="don't ask for confirmation")
    p = sub.add_parser("resend", help="re-send one person's email (same assignment)")
    p.add_argument("name")
    args = ap.parse_args()

    cfg = load_config(args.config)
    {"preview": cmd_preview, "test": cmd_test, "send": cmd_send, "resend": cmd_resend}[args.cmd](cfg, args)


if __name__ == "__main__":
    main()
