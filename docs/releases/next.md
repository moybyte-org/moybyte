# Moybyte next

lead: Moy Home for the kitchen, and a game editor for kids who can't read yet.

- **Moy Home.** Put a console in your kitchen and it shows the time, the weather, your lights and your music. Moy lives behind the clock and waters his plant in the morning. You need Home Assistant running at home. It's in Get Carts.
  [![Moy in his room behind the clock in Moy Home, on a rainy afternoon](media/next/release.webp "Screens recorded on a PC")](https://youtu.be/VIDEO)
  try on: Guition P4 upright, a small console
- **Editor Junior on every console.** Draw a cat, put it on some grass, make it walk. It's all pictures, so kids can use it before they can read.
  try on: T-Deck, CoreS3, Guition S3
- **Touch controls follow your thumb.** Put it anywhere on the left and the stick is there. On big consoles a game can fill the screen's height: Settings, Games, Game picture, Large.
  try on: Waveshare P4, Guition S3, CoreS3
- **Turn the screen.** Big consoles can stand upright or be flipped, so the cable comes out where you want it. Settings, Screen, Which way up, then restart.
  try on: Guition P4, Waveshare P4
- **Backups.** In Settings, Storage and backups, Backups. They go to the SD card, or to your computer if you have no card. Wi-Fi and passwords aren't in them.
  try on: CoreS3 with a card, Guition S3 without one
- **Your work is safer.** With several games open, the Editor could save one over another. That's fixed. If it happened to yours, try Undo, or install it again from Get Carts. Undo survives a restart. A power cut only loses your last change.
  try on: any console
- **New looks.** Two themes, and four moving wallpapers for the big consoles. Emerald Gorge is a screensaver on the small ones too. Themes and wallpapers are in Settings now, under Home and look.
  try on: Waveshare P4 sideways, Guition P4 upright, T-Deck
- **Updating from 0.26.** If the console says "This board can't install updates over Wi-Fi", install once by cable from os.moybyte.com. Your games stay. If Moy Mesh is off on a Zero, turn it on in Settings, Kids and access, Running in the background.
  try on: every board, from the last release
- **For cart makers.** API level 34. net, on_net and wifi are gone: see the [reference](https://github.com/moybyte-org/moybyte/blob/master/docs/api_reference.md). Buttons on a game's own page act when the finger lifts. If you use a crontab, type "cron reload" once.

## Known limits

- Moy Home is not a smoke or gas alarm. Get real detectors.
- The Home Assistant account you give it can control everything there, locks too.
- P4 boards with the newer v3 chip don't work yet.
