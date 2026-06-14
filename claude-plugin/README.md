# Industrial Design AI — Claude Code plugin

This folder turns the repo into a Claude Code **skill** so users who already
run Claude Code can design products without paying for a separate API key —
Claude itself generates the parametric scene, and the local `render.py`
helper produces the SVG.

## Install

Copy (or symlink) the `skills/industrial-design` folder into your Claude
Code skills directory:

```bash
# Windows (PowerShell)
xcopy /E /I /Y "skills\industrial-design" "%USERPROFILE%\.claude\skills\industrial-design"

# macOS / Linux
cp -r skills/industrial-design ~/.claude/skills/industrial-design
```

Claude Code picks up skills automatically on the next session.

## Use

In any Claude Code session, just ask:

> *"Design a minimalist desk lamp, ~35 cm tall, with a conical shade."*

Claude will detect the skill, compose a scene JSON, and run the renderer to
produce `design.svg` in your current directory.

## How it saves you API cost

The standalone Electron app calls the Anthropic API with your own key (you
pay per generation). The Claude Code skill runs **inside your existing
Claude Code session**, so generating designs uses no additional API budget
beyond the session you're already in.
