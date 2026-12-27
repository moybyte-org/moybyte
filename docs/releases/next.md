# Moybyte next

lead: Children make games with picture blocks on every console, the touch controls come to your thumb, the big screens can stand upright, and Undo remembers.

- **Editor Junior on every console.** The picture blocks for children who can't read yet now fit the T-Deck, the CoreS3 and the Guition S3 too. A child draws someone, puts them on a level and makes them walk, jump and fall, by finger, with a gamepad or with keys alone. A new game can go on to a next level, and has room for many more pictures. Play goes back to Junior, and Fix in Junior on the pause card opens the game where it was. In the full Editor an arrow goes back to Junior. A long list of rules follows the finger, on the big screens too.
  try on: T-Deck, CoreS3, Guition S3 upright; one P4 for the big Junior
- **The kids desk makes games everywhere.** Its Make tab lists games and what the child made, and New starts a Junior game with nothing to answer. Moy says the first steps: draw someone, put them on the level, make them move. Built-in games can't be deleted there. The setup on a small console ends with playing Moy's Jump and then changing it.
  try on: any console, set up again with the kids desk; the T-Deck for the setup's end
- **Touch controls that come to your thumb.** Put your thumb down on the left and the stick is there, and it goes along when you slide past its edge. On an upright big screen the stick and the buttons are larger. Settings has a new row, Touch controls: Beside the game or On top of it, drawn as thin outlines over the picture. The CoreS3, whose games fill its screen, now has touch controls too.
  try on: Guition P4 upright and sideways, Waveshare P4 (starts with On top), CoreS3, Guition S3
- **Harpoon Pop and Bullet Storm are played with the stick and buttons.** Neither follows a finger or a tap any more. Bullet Storm is also shorter.
  try on: CoreS3 without a gamepad, T-Deck
- **The big screens stand upright.** Choose it at Screen in Settings and restart. The desk, the home and every part of the Editor have a page for a tall screen, and a game takes the largest size that fits.
  try on: Guition P4, Waveshare P4, Elecrow P4
- **Undo remembers.** It works after a save, after Play, in another tab and after a restart, in the Editor and in Junior alike. The first change you make to a picture, a map or a sound can be undone too. Changes to blocks, in both, no longer hold the picture still while they are saved.
  try on: T-Deck and CoreS3 (Blocks and Junior), any console for Undo after a restart
- **Your work is safer.** Restart and Sleep save what you have open first, and say so if they can't. The browser asks before you close a tab with something unsaved, and says "saved" only once the console has it. A note, a drawing or a story open in one place can only be read in the other, so neither writes over the other. A full console says that a change wasn't saved, and its games still open. Settings, Wi-Fi networks and paired browsers are no longer lost when the card fails for a moment, and a power cut in the middle of a save costs a file on the card far more rarely; one an older version had left damaged is put right the next time it is saved.
  try on: a console with its browser page open beside it; the T-Deck and the CoreS3 for the card
- **A console's browser page, quicker and lighter.** It comes from the internet once and your browser keeps it, so it no longer takes 3 MB of the console. Works offline in Settings keeps a copy on the console for a place with no internet. The page can now change the console's Wi-Fi networks, and a game on the console keeps running smoothly while the page saves.
  try on: every console with a screen; CoreS3 without a card for Works offline
- **Starting up is calmer.** The screen starts at the brightness you chose instead of flashing bright, and the T-Deck's opening animation stops less. A service or wallpaper that crashes the console twice at the start is turned off, and the console says which. Services in Settings shows what is running and the memory it uses. The T-Deck finds its card again after a restart, where it could get stuck.
  try on: T-Deck and CoreS3 with a card and a low brightness
- **Updates that go back.** When an update doesn't start, the console puts the version before it back. It now keeps that good version safe even if the next update fails as well, and it opens on its desk instead of the recovery screen.
  try on: T-Deck (done with test images: two bad updates in a row, and a restart in the middle)
- **Quicker and smoother.** Apps and games open a little sooner, and long games in Python keep their speed. On the Guition S3, Harpoon Pop, Brick Siege and Star Catcher now run as smoothly as on the T-Deck. A page that scrolls in an app draws only what is new. A tap shorter than a frame counts on the T-Deck and the CoreS3. Bluetooth waits for room when a big game has the memory, and starts by itself afterwards. A match between two consoles plays at the highest speed the slower one can hold, instead of stuttering. Imported PICO-8 games with more than eight tabs start again. A game you type in stands above the on-screen keyboard.
  try on: Guition S3 (Harpoon Pop and Brick Siege), T-Deck (Bluetooth on, then a big game), a P4 (Letter Blitz), a match between a P4 and a CoreS3
- **Big games get a P4 to themselves.** A game that asks for it starts alone, with the console out of its way and every other app closed, and the desk is back a few seconds after it ends. Pause, volume, brightness and touch controls work there too, and a game that crashes brings you back to the desk. Faster games in Settings switches it off.
  try on: a P4 with the newest Retro and a PlayStation game (the Retro in the store does not ask for it yet)
- **Small things.** A game that paints its picture once and then adds to it, as a drawing game does, looks the same on every console; on the T-Deck and the CoreS3 it could flicker. The Guition P4's microphone records. In the Code tab, Tab and Enter never replace the word you typed with a similar one. Get Carts offers the newest version of a cart your console can run. A new console says once which key pauses a game.
  try on: Guition P4 (record a sound), T-Deck (Code tab), CoreS3 (a game that calls cls only once)
- **For cart makers: API levels 23 to 26.** [One page](https://github.com/moybyte-org/moybyte/blob/master/docs/api_reference.md) has every name now, with an example. 23: a compiled module's memory stated for one chip. 24: the microphone, Bluetooth, USB, MIDI, the lights, LoRa, the web and the music player are the same calls in Python, Lua and C; Python has dev_open for the radio link; world.after is the world's timer, and world.within takes the kind first; a compiled game can have a picture as its background, and one that is native code alone has sound, saves and its permissions. The names net, on_net and wifi are gone: use players() with the lobby, dev_open("net") and moybyte.http. 25: pictures on buttons, toggles and tabs, and colours by name in ui.cells. 26: a compiled game can ask for a start of its own on a P4. In Lua, an app's ui.after now counts milliseconds, where it ran a thousand times too early.
  try on: any console, with a cart that uses one of these

## Known limits

- Going back from a failed update is safest on a console installed again by cable with this version. On the others, losing power at the wrong moment while it goes back can still cost the version before.
- Losing power at exactly the moment a cover, a game's picture or a synced file is replaced can still cost that file.
- In Editor Junior, a thing that walks by itself on a wide level turns round at the edge of each screen, not at the end of the level.
- Boards with the newer ESP32-P4 chip (v3) have no Moybyte to install yet. The website now says so before it writes anything.
- A console's browser page needs the internet the first time a browser opens it, unless Works offline is on.
