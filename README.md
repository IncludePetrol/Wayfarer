<h1 align="center">
  <img src="assets/wayfarer-logo.svg" alt="Wayfarer" width="460">
</h1>

A route assistant for Elite Dangerous, built for long hauls: Colonia, the colonisation
regions, deep-space expeditions — anywhere the trip is measured in hundreds of jumps
and the tedious part is the paperwork between them.

Wayfarer plots through the [spansh.co.uk](https://spansh.co.uk) galaxy plotter using
your *actual* ship, read straight out of the game's journal. It keeps a live jump list,
draws an Elite-styled overlay on top of the game, and puts each next system on your
clipboard the moment you drop out of witchspace.

Made by **CMDR Shadowflame#012**.

<p align="center">
  <img src="docs/overlay.png" alt="The overlay, showing the next system, fuel and the jumps ahead" width="330">
</p>

<p align="center">
  <img src="docs/route.png" alt="The ROUTE tab, with a 49-jump route to Colonia plotted" width="820">
</p>

---

## What it does

**Reads your ship for you.** No Coriolis export, no EDSY link, no typing in your
optimal mass. The game writes a `Loadout` entry to its journal on every login and every
outfitting change, and that entry contains the drive, the engineering modifiers, the
mass, the tanks and the Guardian booster. Wayfarer turns that into the plotter's
parameters directly.

It also checks its own work: the journal publishes the ship's maximum jump range, and
Wayfarer recomputes that number from the values it extracted. If the two disagree, the
SHIP tab says so instead of quietly plotting a route your ship cannot fly.

<p align="center">
  <img src="docs/ship.png" alt="The SHIP tab, showing the drive, masses and the range cross-check" width="820">
</p>

**Plots through Spansh.** Routes come from the [galaxy
plotter](https://spansh.co.uk/exact-plotter) — the one that takes the ship's real
physics rather than a jump range you type in. All its options are exposed: algorithm,
neutron supercharging, FSD injections, secondary-star avoidance, cargo, already-charged
drive. Destination names autocomplete against Spansh's system index.

**Corrects for a Mk II drive's neutron boost.** Spansh assumes every neutron
supercharge multiplies the jump by 4. The Mk II Supercharge Optimised drive the Caspian
Explorer can carry gets **+500%, so ×6**, and the plotter has no field for it: routes
come back using two thirds of each boosted jump. Wayfarer detects the drive and hands
the plotter the extra range instead, which is exactly equivalent — the fuel equation
divides distance by optimal mass, so the fuel figures come back unchanged. On a
20,000 ly run to Colonia that is **51 jumps instead of 81**. The range it buys only
exists straight after a boost, so every jump that does *not* leave a neutron is checked
against the ship's real range and flagged if the plotter used one. Untick *Correct for
this drive's boost* on the ROUTE tab to plot the conservative way.

**Follows you down the route.** Every `FSDJump` advances the jump list automatically,
matched on the system's id64 so a same-named system cannot confuse it. Take a detour and
the overlay tells you that you are off route; the route survives closing the app or
restarting the game.

**Shows an overlay over the game.** Next system, its spectral class, whether it is
scoopable, distance, jumps and light years remaining, fuel, how many jumps until the
next scoopable star, and the systems after that. Locked by default so clicks pass
straight through to the game.

**Counts down the fuel scoop.** Drop into the corona and the overlay puts up how many
seconds are left until the tank is full, so you can watch the star instead of the fuel
gauge and pull away the moment it tops off. Scoop rate depends on the star and on how
close you are sitting to it, so there is nothing to look up — Wayfarer measures it off
the gauge as it climbs and follows it if you move in or out.

**Matches your HUD colour.** If you have re-tinted the cockpit interface through
`GraphicsConfigurationOverride.xml`, Wayfarer reads the same colour matrix the game
uses and derives its entire palette from it. Otherwise, pick from a set of presets or
enter a hex colour. The whole interface — window, overlay and tray icon — is built from
that one accent, so it stays part of your cockpit rather than sitting on top of it.

<p align="center">
  <img src="docs/themes.png" alt="The overlay in the Elite Orange, Ice Blue, Thargoid Green and Amethyst presets" width="900">
</p>

**Copies the next system on arrival.** The thing you would otherwise alt-tab for.

**Talks to you.** A voice assistant reads the things you would otherwise have to look
away from the canopy to see: the system you just arrived in, the next one and how far,
a neutron coming up, fuel running down, the drive wearing out, the auto-plot counting
itself in. It speaks through the voices Windows already has installed — pick one on the
VOICE tab, set speed, pitch and volume, and press *Test*.

The lines are deliberately clipped — `Next, {next_system}.`, not a sentence about it.
A jump on the neutron highway is over in twenty seconds, announcements queue rather
than talk over each other, and anything already on the overlay does not need saying
out loud. An arrival says at most three things, and only the most pressing of the
hazards rather than all of them.

Every one of the forty-odd lines can be reworded or switched off individually, because
what is useful on a 200-jump grind to Colonia is noise on a short hop. The wording is a
template: anything in braces is filled in from the live game state, and a placeholder
with nothing behind it drops out of the sentence rather than leaving a hole in it.
*Say* on any row reads that line back to you with real data in it.

Wayfarer picks an English voice on its own, which matters more than it sounds: the
announcements are written in English, and a voice set to another language reads the
numbers in that language — *447 light years* comes out as
*quattrocentoquarantasette*. The list is ordered by how good the voice actually sounds:
the natural ones first, then the plain ones, then the old *Desktop* voices last, with
English ahead of the rest inside each group.

<p align="center">
  <img src="docs/voice.png" alt="The VOICE tab, with the voice picker and the editable announcement lines" width="820">
</p>

Getting that list right takes some care. Windows exposes voices through two speech
backends that see different sets, it only offers an application the ones matching the
system locale, and the natural voices are published under a locale that has nothing to
do with the language they speak — so Wayfarer walks every locale of both backends and
selects a voice by finding where it actually lives rather than by asking for it by
locale, which is what makes a natural voice speak instead of silently falling back to
whatever the backend had loaded. Anything you install through **Settings → Time and
language → Speech** shows up too.

**Auto-plot (experimental).** Optionally opens the galaxy map, pastes the next system
and plots it, a few seconds after you arrive — with a visible countdown you can cancel
with Escape. On a neutron it waits until you have taken the boost. See the caveats
below.

Past 400 ly it *targets* the system instead of plotting to it. A jump that long only
exists off a neutron supercharge, and the game's own plotter will not route through
one — asked to plot it, it either refuses or lays in a completely different route and
takes the rest of the run with it. Targeting leaves the jump as the single direct one
your plotted route intends. The distance is a setting, and 0 turns it off.

Targeting means clicking a button that, unlike the system the map flies to, is not in
the middle of the screen — and where it lands depends on the display. So you point at
it once: **Pick the target button** on the automation tab drops a near-transparent
sheet over the desktop with the galaxy map still visible underneath, and records where
you click as a fraction of the whole desktop. That survives a change of resolution and
reaches a second monitor. Rearranging your monitors means picking it again.

**Watches the frame shift drive.** Every neutron boost wears the drive down and the
game only publishes a real integrity figure at a loadout or an AFMU repair, so
Wayfarer carries the reading forward across the boosts in between — shown with a `~`
while it is an estimate. Below 65% it suggests an AFMU repair at the next stop, below
40% it says to stop and do it now. The ship tab shows the figure and how many AFMUs
you are carrying.

What a boost costs is not the same on every drive — around 0.8% of integrity on a
size 5, around 0.12% on a size 8 — so a single constant is wrong by a factor of seven
across that range and will tell you a healthy drive is nearly finished. Rather than
guess, Wayfarer reads your own past journals: any session that starts and ends with a
loadout for the drive you are flying gives a health drop and the number of boosts that
caused it, which is a direct measurement of the drive itself. The ship tab says whether
the figure was measured and across how many boosts. A drive with no boosts on record
yet falls back to an estimate from its size.

---

## Requirements

- Windows
- Elite Dangerous running in **Borderless** or **Windowed** mode

Exclusive fullscreen puts the game above every other window in the system, so no
overlay — from Wayfarer or anything else — can appear over it. Borderless looks
identical and costs nothing on modern hardware.

Nothing else. Python is not required to *run* Wayfarer; it is only needed if you want
to run from source or build the executable yourself.

## Download

Grab **`Wayfarer.exe`** from the [releases page](../../releases/latest) and run it.
That is the whole installation: one file, no installer, no Python, no dependencies.
Put it wherever you like — it keeps its settings in `%APPDATA%\Wayfarer`, not next to
itself, so it works just as well from a Downloads folder as from Program Files.

The first launch takes a couple of seconds longer than later ones: the executable is a
compressed bundle and has to unpack itself before it can start.

> **Windows may warn you the first time.** The executable is not code-signed —
> certificates cost more than a hobby project earns. SmartScreen will say "Windows
> protected your PC"; choose **More info → Run anyway**. Your antivirus may also take
> an interest, because Wayfarer legitimately does two things malware also does: it
> sends keystrokes to another window and it reads your clipboard. If you would rather
> not take that on trust, build it yourself from source — see below — or run from
> source directly.

## Run from source instead

If you have Python 3.11 or newer:

```sh
pip install -r requirements.txt
```

Then double-click **`Wayfarer.bat`**. It probes your installed Pythons, picks the one
that actually has PySide6, and starts the app with that interpreter's `pythonw.exe` so
no console window sits behind the game. If several Pythons are installed — common on
Windows, and easy to trip over when `python` on your PATH is not the one you installed
the dependencies into — this sorts it out for you.

**`Wayfarer (console).bat`** does the same thing but keeps a terminal open so you can
watch the log. Use it when tuning the auto-plot sequence or chasing a problem.

Or run it directly:

```sh
python -m wayfarer
```

Closing the window quits Wayfarer, overlay included. To keep it running with the window
out of the way, use **Hide window** on the tray icon instead.

## Build the executable

```sh
python packaging/build.py
```

This writes `dist/Wayfarer.exe` — about 57 MB, since it carries its own Python and the
part of Qt the app uses. Build it with the same interpreter that has PySide6 installed:
the build bundles whatever Qt that interpreter can see. Install PyInstaller first with
`pip install pyinstaller`, and keep **PySide6-Addons** installed or the built executable
will have no voice.

---

## Using it

1. Start the game and board your ship. Wayfarer picks up your commander, system and
   ship within a second or two — check the **SHIP** tab if you want to see what it read.
2. On the **ROUTE** tab, type a destination and press **Plot route**. Long routes take
   Spansh a little while; the status bar keeps you posted.
3. Fly. The overlay and the jump list follow along on their own.

If you wander off the plotted path, hit **Re-plot from here** to plot again from
wherever you actually are, keeping the same destination.

Double-clicking any row in the route table copies that system name.

### When Spansh stops short

The plotter answers `ok` even when it gives up before reaching the destination —
usually on very long trips in a short-range ship. Wayfarer detects this by checking the
distance remaining at the final system, and labels the route *incomplete*. Fly what you
have, then re-plot from the end of it.

---

## Auto-plot, honestly

This is the one feature that can misbehave, so it is off by default and worth
understanding before you switch it on.

<p align="center">
  <img src="docs/automation.png" alt="The AUTOMATION tab, with the auto-plot settings and the long-jump handling" width="820">
</p>

The galaxy map has no API. Auto-plot works by replaying what you would do by hand:

1. park the mouse pointer in the middle of the screen and press the galaxy map key,
2. **↑** then **Space** to open the search field,
3. **Ctrl+V** to paste the system, then **↓** and **Space** to pick it off the results,
4. wait for the map to fly there, then **hold the left mouse button for a second and a
   half** in the middle of the screen to plot the route,
5. **Escape** twice to back out and close the map.

On a **neutron star the countdown does not start on arrival**: plotting a new route
while you are lining up the jet cone throws away the target you are about to
supercharge from. Wayfarer waits for the boost itself — the journal's `JetConeBoost` —
and only then starts counting down. The overlay says so while it waits. Jump away
without boosting and the wait is simply dropped.

That sequence depends on the current galaxy map layout, which Frontier changes between
updates, and on how fast your machine loads the map.

Its guarantees:

- It never runs unless you turn it on.
- A visible countdown appears first, and **Escape cancels it** at any point during the
  countdown.
- It only runs while Elite Dangerous is the foreground window, re-checked before every
  single step. Alt-tab away and it stops — and it lets go of the mouse button if it was
  holding one.
- It only ever presses keys and mouse buttons. It does not read or write game memory,
  and it does not touch the network on the game's behalf.

If the timings do not suit your machine, **Edit sequence** exposes the whole macro as
JSON — every key, click and delay — and **Test now** runs it on demand so you can tune it
without waiting for a jump. Step actions are `key`, `paste`, `wait`, `mouse_move`
(`x`/`y` as fractions of the screen, `0.5` being the centre), `mouse_hold` (`button`,
`seconds`) and `mouse_click`.

### The joystick problem

Wayfarer reads your real bindings out of `Custom.*.binds`, so it presses *your* galaxy
map key. But if your galaxy map is bound to a **HOTAS or joystick button**, synthetic
keystrokes cannot reproduce it — pressing a HID button requires a virtual device driver,
which is out of scope for a tool like this.

The fix is painless: in the game's controls, add a *secondary* binding for **Open Galaxy
Map** on any keyboard key. Your existing joystick binding keeps working untouched.
Wayfarer will find the keyboard one automatically. Alternatively, set a key by hand in
the AUTOMATION tab.

The tab tells you which situation you are in.

---

## Where things live

| What | Where |
|---|---|
| Settings | `%APPDATA%\Wayfarer\settings.json` |
| Saved route | `%APPDATA%\Wayfarer\route.json` |
| Auto-plot macro | `%APPDATA%\Wayfarer\autoplot_sequence.json` |
| Log | `%APPDATA%\Wayfarer\wayfarer.log` |
| Game journal | `%USERPROFILE%\Saved Games\Frontier Developments\Elite Dangerous` |

None of these are hardcoded. Wayfarer asks Windows where your saved games actually
live, so a relocated Saved Games folder — moved to another drive, or redirected into
OneDrive — is found anyway.

The **ABOUT** tab shows the journal folder it settled on and how many journal files it
found there. If it found none, nothing else in the tool can work, so it says so plainly
and lets you point it at the right folder yourself. **Detect it again** puts it back to
automatic.

---

## How the ship maths works

Jump range in Elite Dangerous is:

```text
range = optimal_mass / total_mass * (fuel_burned / fuel_multiplier) ** (1 / fuel_power)
        + guardian_booster_bonus
```

`optimal_mass` and `fuel_burned` come from the drive, adjusted by any engineering the
journal reports. `fuel_multiplier` and `fuel_power` are fixed properties of the drive's
rating and size. `total_mass` is the unladen hull plus fuel plus cargo.

The game's own `MaxJumpRange` is this equation evaluated at `unladen + one jump's fuel`,
which is what makes it usable as a cross-check. On an unmodified SCO 4A in a Kestrel
Mk II, Wayfarer's computed value and the game's agree to six decimal places.

A drive released after this version of Wayfarer still follows the established naming
scheme, so its fuel constants can be derived from its name and its optimal mass
back-solved from the reported maximum range. Unknown ships are handled the same way:
the game writes a `Ship_Localised` name next to the internal symbol, and Wayfarer
learns and remembers those pairings as it sees them.

---

## Project layout

```text
wayfarer/          the application
  journal/         reads the game's journal, Status.json and NavRoute.json
  gamedata/        drive and star reference figures, and the jump-range maths
  automation/      clipboard, keystroke sending, the galaxy-map macro
  voice/           the spoken assistant and its announcement catalogue
  ui/              settings window, overlay, theming
packaging/         PyInstaller recipe, build script and the .ico
tools/             development helpers - previews, screenshots, smoke test
assets/            the logo, in SVG
docs/              the screenshots this README uses
```

Two scripts worth knowing about if you are changing anything visual:

```sh
python tools/smoke_test.py          # builds the whole app headlessly and reports
python tools/make_screenshots.py docs   # regenerates the README images
```

`make_screenshots.py` always shoots in the stock Elite Orange regardless of your own
theme, and never writes your settings file.

---

## Licence

Wayfarer is free software under the **[GNU General Public License v3.0](LICENSE)**.

You may use it, study it, change it and pass it on. If you distribute it — modified or
not — you must keep the copyright notice and the credit to **CMDR Shadowflame#012**,
provide the source, and license what you distribute under the GPL as well. It cannot be
folded into a closed-source product.

It comes with no warranty of any kind.

## Credits

- **CMDR Shadowflame#012** — author
- [Spansh](https://spansh.co.uk) — the galaxy plotter that does the actual routing
- [coriolis-data](https://github.com/EDCD/coriolis-data) — community-maintained module
  reference figures

Wayfarer reads the log files the game already writes and sends keyboard input you have
configured. It does not read or modify game memory, inject code, or automate anything
the game does not let you do by hand.

Not affiliated with or endorsed by Frontier Developments. Elite Dangerous is their
trademark.

o7
