# 🎅 Secret Santa

Draws names and emails everyone a festive link. Opening it plays a little game
on their phone — shake a stubborn present open, then scratch the frost off a
golden ticket — which reveals who they're buying for.

- `santa.py` — draws names (nobody gets themselves; everyone gives and gets exactly once) and sends the emails. Python standard library only.
- `docs/index.html` — the game. One static page, hosted for free. **It contains no names**: each person's assignment travels scrambled inside their own link (`…/#token`).
- `config.toml` — event details + everyone's name/email. Git-ignored.
- `draw.sealed` — created on the first `send`. The draw, scrambled so nobody (including you) sees it by accident. Lets you resume a half-finished send or `resend` a lost email without re-drawing. Git-ignored.

## 1. Fill in `config.toml`

Set the `date`, `budget` and `note` (any can be left `""` to hide it), and check
`username` is the Gmail account you'll send from. Add `avoid = ["Name"]` to a
participant if they must not draw someone (e.g. their partner).

## 2. Host the game (GitHub Pages, free)

Email apps don't run JavaScript, so the game lives on a web page. From this folder:

```sh
git add -A && git commit -m "Secret Santa"          # config.toml, family.txt, draw.sealed are git-ignored
gh repo create secret-santa --public --source=. --push
gh api -X POST repos/{owner}/secret-santa/pages -f "source[branch]=main" -f "source[path]=/docs"
```

After a minute it's live at `https://<your-github-username>.github.io/secret-santa/`.
Put that in `config.toml` as `game_url`. (Opening it without a token shows a
friendly "missing name tag" page.)

## 3. Gmail app password

Gmail needs an **App Password** (not your normal password): turn on 2-Step
Verification, then create one at <https://myaccount.google.com/apppasswords>.
The script prompts for it, or you can set `SANTA_SMTP_PASSWORD`.

## 4. Try it, then send

```sh
uv run santa.py preview              # sample email + game in your browser (sample names)
uv run santa.py test you@gmail.com   # a real sample email — open it on your iPhone
uv run santa.py send --dry-run       # who would be emailed (draws nothing)
uv run santa.py send                 # draw once, seal it, email everyone
uv run santa.py resend NAME          # someone lost theirs? same assignment, re-sent
```

The `preview` and `test` commands use the sample names *Jingles → Mrs. Claus*,
so you can test as much as you like without spoiling anything. If `send` fails
partway (network blip, wrong password), just run it again — it only emails the
people who haven't been sent theirs yet, with the same draw.

Tell folks to check spam if it doesn't show up.

## Starting over

Delete `draw.sealed` and run `send` again for a completely new draw — everyone
gets a new email, and the old links still show the old assignment, so make sure
they know to use the newest one.
