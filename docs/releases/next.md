# Moybyte next

lead: Moy Home for the kitchen, and a game editor for kids who can't read yet.

- **Moy Home.** Put a console in your kitchen and it shows the time, the weather, your lights and your music. Moy, our mascot, waters his plant behind the clock. It's in Get Carts and needs Home Assistant, a smart-home program.
  ![Moy reads by the window, beside the clock in Moy Home, in the evening](media/next/moyhome.png)
  try on: Guition P4 upright, a small console
- **Editor Junior on every console.** Kids can make a game without reading. Draw a cat, put it on some grass, make it walk.
  try on: T-Deck, CoreS3, Guition S3
- **Touch controls follow your thumb.** Touch anywhere on the left and the stick appears there. On big consoles (7 inches and up) a game can be bigger: pick Large in Settings→Games→Game picture.
  try on: Waveshare P4, Guition S3, CoreS3
- **Turn the screen.** Big consoles can stand upright or be flipped, so the cable comes out where you want it. Settings→Screen→Which way up, then restart.
  try on: Guition P4, Waveshare P4
- **Backups.** Copy your work to the SD card, or to your computer if you have no card: Settings→Storage and backups→Backups. Wi-Fi settings and passwords aren't included.
  try on: CoreS3 with a card, Guition S3 without one
- **Fewer lost changes.** With several games open, the Editor could save one over another. That's fixed. If it happened to you, try Undo, even after a restart. Updates leave games you changed on the console alone. A power cut can lose your last change.
  try on: any console
- **New looks.** Two themes, and four moving wallpapers for the big consoles. Emerald Gorge is also a screensaver on small consoles. They're all in Settings→Home and look.
  try on: Waveshare P4 sideways, Guition P4 upright, T-Deck
- **Updating from 0.26.** If the console can't update over Wi-Fi, install once by cable from os.moybyte.com. That erases games that aren't on an SD card. If you use our messenger Moy Mesh on a Zero, check it's on in Settings→Kids and access→Running in the background.
  try on: every board, from the last release
- **For cart makers.** API level 35, with gradients in drawings. moybyte.at works in Lua and compiled carts. net, on_net and wifi are gone: see the [reference](https://github.com/moybyte-org/moybyte/blob/master/docs/api_reference.md). Buttons on a game's page act when the finger lifts. If you use a crontab, type "cron reload" once.

## Known limits

- Moy Home is not a smoke or gas alarm.
- The Home Assistant account you give it can control everything, locks too.
- P4 boards with the newer v3 chip don't work.
