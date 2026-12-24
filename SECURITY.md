# Security policy

## Supported versions

The latest release gets fixes. Older releases do not.

## Reporting a vulnerability

Write to <ali@gallowforge.dev>, or use "Report a vulnerability" on the repository's Security tab. Please do not open a public issue for it.

Say what you ran, on which file, and what happened. A file that reproduces the fault helps most. You will get an answer, and a fix or a reason, and credit in the changelog if you want it.

## What the tools do with your files

- They read and write files on your machine only. Nothing in this repository opens a network connection, and nothing is sent anywhere.
- YAML is read with `yaml.safe_load`. A shot list, ledger or price table cannot run code.
- `beatmap.py` reads PCM WAV files itself. For any other audio format it runs `ffmpeg` from your `PATH` to decode the file, with the path passed as one argument and no shell.
- `archive.py` hashes the files of the folder you point it at and writes `MANIFEST.sha256` and `manifest.json` into that folder.
- The installers write only `forge-*` folders inside the skills folder you name (default `~/.claude/skills`). They replace or remove a folder only if it is directly inside that skills folder, is not a link, and carries their own marker file, `.forge-engine`.

## What counts

A file that makes a tool run code, write outside the folder it was given, or remove something the installer did not make is a vulnerability. A wrong price, a wrong beat or a missed lint finding is a bug: open an issue.
