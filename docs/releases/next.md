# Moybyte next

lead: Moy Home for the kitchen, and a game editor for kids who can't read yet.

- **Moy Home.** Put a console in your kitchen and it shows the time, the weather, your lights and your music. You need Home Assistant running at home. Moy lives behind the clock and waters his plant in the morning. It's in Get Carts.
  [![Moy in his room behind the clock in Moy Home, on a rainy afternoon](media/next/release.webp "Screens recorded on a PC")](https://youtu.be/VIDEO)
  try on: Guition P4 upright, a small console
- **Editor Junior on every console.** Draw a cat, put it on some grass, make it walk. It's all pictures, so kids can use it before they can read.
  try on: T-Deck, CoreS3, Guition S3
- **Touch controls follow your thumb.** Put it anywhere on the left and the stick is there. On the big consoles Settings, Game picture, Large makes a game fill the screen's height.
  try on: Waveshare P4, Guition S3, CoreS3
- **Big screens can stand upright.** Settings, Screen, Which way up, then restart.
  try on: Guition P4, Waveshare P4
- **Backups.** Settings, Storage and backups, Backups. They go to the SD card, or to your computer if you have no card. Wi-Fi and passwords aren't in them.
  try on: CoreS3 with a card, Guition S3 without one
- **Your work is safer.** Undo still works after a restart, and restarting from the menu saves first. A power cut can lose your last change, but not the game. Changing a copied game's map doesn't break it anymore. If yours broke, start it again.
  try on: any console
- **New looks.** Two themes, Window and Printed, and four moving wallpapers for the big consoles. Emerald Gorge is also a screensaver on the T-Deck, CoreS3 and Guition S3.
  try on: Waveshare P4 sideways, Guition P4 upright, T-Deck
- **Updating from 0.26.** If it breaks off and the console says "This board can't install updates over Wi-Fi", install once by cable from os.moybyte.com. Your games stay. If Moy Mesh is off on a Zero, turn it on again in Settings, Kids and access, Running in the background.
  try on: every board, from the last release
- **For cart makers.** API level 32. net, on_net and wifi are gone, the [reference](https://github.com/moybyte-org/moybyte/blob/master/docs/api_reference.md) has what to use now. If you use a crontab, type "cron reload" once.

## Known limits

- Moy Home is not a smoke or gas alarm. Get real detectors.
- The Home Assistant account you give it can control everything there, locks too.
- P4 boards with the newer v3 chip don't work yet.
