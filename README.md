# Hachi Hops Home! 🌸

A cute browser platform game inspired by the manga *Nana*. Play as Hachi (Nana Komatsu) on her way from a snowy
hometown to a fresh start in Tokyo: dodge pigeons, bounce off awnings, grab your tickets and bentos, and find Room 707.

*Fan-made, non-commercial project. Not affiliated with the creators or publishers of* Nana.

**Built with:** Python + Flask (serves the page and level data) · JavaScript + HTML5 Canvas (the game itself) ·
Web Audio (all sound and music is generated live, no audio files)

## Play

- **Online:** open the GitHub Pages link in this repo's About box.
- **On your computer:** see [Run it locally](#run-it-locally).

## Features

- **4 levels**, 3 hearts each. Falling or touching a hazard costs a heart. Zero hearts = Game Over, then retry the level.
  1. **Snowy station**: icicle spikes, angry pigeons and icy patches. Catch the Shinkansen.
  2. **Tokyo street and apartment**: bicycles, bouncy awnings, falling flowerpots and crates. Grab the room key, reach Room 707.
  3. **Harajuku / Shibuya**: moving clothing racks, LED billboards, a lift, shopper crowds that shove you and cars on a crosswalk timer. Collect 10 of 16 items, then meet Nana.
  4. **Housewarming party** in Room 707: wobbly tables, sliding boxes, boiling pots and falling teacups. Collect 8 of 13 party items before the 80-second doorbell.
- **Visual-novel story** between levels and a confetti celebration at every goal.
- **Kawaii art style**: soft pastels, warm brown outlines, pixel hearts. You can drop in your own hand-drawn sprites
  (see `static/images/hachi/README.txt` and `static/images/nana/README.txt`).
- **Live-generated sound**: effects and music made with the Web Audio API. Press **M** to mute.
- **Works offline**: the round Fredoka font loads from Google Fonts, but the game falls back to other rounded fonts without it.

## Controls

| Key | Action |
|---|---|
| ← / A, → / D | Move |
| ↑ / W | Jump |
| P | Pause / resume |
| Enter / Space | Confirm / next line of the story |
| Esc | Skip a story scene, or open the main menu while paused |
| R | Restart level |
| M | Mute / unmute |

## Run it locally

You need Python 3.11+.

```bash
pip install -r requirements.txt
python app.py
```

Then open <http://127.0.0.1:5000>.

Debug mode is **off** by default. For development only, turn it on with `set HACHI_DEBUG=1` (Windows) or
`export HACHI_DEBUG=1` (macOS/Linux) before running. For a real deployment use a production server, for example
`gunicorn app:app`, behind HTTPS.

## Publish on GitHub Pages

GitHub Pages hosts plain files only, so export a static copy of the game first:

```bash
python export_static.py
```

This fills the `docs/` folder. In the repo go to **Settings → Pages → Deploy from a branch**, pick `main` and `/docs`.
Run the script again after any change to the game.

## How it works

- **Python owns the rules and data:** level layouts, physics numbers, key bindings, story text and the player/hearts model.
  Flask serves them as JSON (`/api/config`, `/api/levels`, `/api/story`, `/api/sprites`).
- **The browser runs the game:** `game.js` runs a fixed 60-step-per-second loop, so the game plays at the same speed on any screen,
  and draws everything on a `<canvas>`.

## Security

This project went through a security review. The game runs in the browser, has no accounts, no database and no player-typed input,
so the attack surface is small. What was found and fixed:

| Finding | Fix |
|---|---|
| Flask **debug mode** was on by default (stack traces, source paths and an interactive console) | Off by default; opt in with `HACHI_DEBUG=1` |
| Server **version banner** in every response | Generic `Server` header |
| **No security headers** | Content-Security-Policy, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` |
| **No `.gitignore`** (risk of committing secrets later) | Added, covering `.env`, keys and `__pycache__` |

Errors now return a short generic message and details go only to the server log. Run the security tests with:

```bash
pip install pytest
python -m pytest tests -v
```

The 109 tests cover input validation, forged score/level requests, error handling, safe browser output and configuration.

**Known limitations**

- **Game state lives in the browser.** Score, level and lives can be changed by a player with developer tools. This is fine for a
  single-player game with no leaderboard. A leaderboard or saved progress would need server-side checks.
- The Google Fonts stylesheet is loaded from an outside site (no integrity check). Self-hosting the font would remove this.

See [`SECURITY_FINDINGS.md`](SECURITY_FINDINGS.md) for the full findings log.

## Project layout

```
platform-game/
├── app.py                  Flask server: page, JSON API, error handling and security headers
├── export_static.py        Builds the static copy in docs/ for GitHub Pages
├── requirements.txt        Python dependencies
├── SECURITY_FINDINGS.md    Security findings and fixes
├── templates/index.html    The page with the <canvas>
├── tests/test_security.py  Security test suite
├── game/                   Python game data and rules
│   ├── config.py           Screen size, physics, key bindings
│   ├── game_state.py       GameState enum + GameSession (flow, score, level)
│   ├── player.py           Player data + take_hit / respawn rules
│   ├── story.py            Visual-novel dialogue between levels
│   └── level.py            The 4 levels as data
└── static/
    ├── css/style.css       Page styling
    ├── images/             Sprites (add your own here)
    └── js/                 Browser code, one job per file
        ├── game.js         Entry point: key flow + main loop
        ├── state.js        Shared game state
        ├── api.js          Loads config, levels and story from Flask
        ├── input.js        Keyboard tracking
        ├── player.js       Movement and physics
        ├── level.js        Level loading, pickups, falls, goal
        ├── update.js       One frame of game logic
        ├── render.js       Canvas drawing
        ├── story.js        Goal celebration + story scenes
        ├── audio.js        Sound effects and music (Web Audio)
        ├── screens.js      Title, pause and level intro screens
        ├── style.js        Kawaii style kit (outlines, hearts, faces, sparkles)
        ├── camera.js, fx.js, geometry.js, sprites.js, hachi.js, people.js, ending_scene.js
        └── theme_*.js, *_scenery.js, *_decor.js, props*.js   Art for each level
```

## AI tools used

- **Claude Code**: architecture scaffold
- **Cursor**: feature development
- **Claude**: security review, hardening and the test suite

AI-generated code was security-reviewed and tested before release. See the Security section for what that review found.
