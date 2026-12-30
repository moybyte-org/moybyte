# Start here

The Handbook's first pages, on its Learn shelf (runtime/apps/handbook_app.py
shows them; tools/handbook_build.py builds them into the console): the
console as a new player meets it, a page a thing, before the game-making
chapters (`docs/handbook/first_game.md`, which also lists the marks these
pages use). A word between single stars is a name the console shows (an
app, a tab, a menu row or a button): the page shows it without the stars,
and tests/test_handbook.py fails a name the console has no text for. A page
whose id line says `on=desk` is shown only on a board with a desk. A step
shows a frame of the console with `<!-- picture=NAME -->` under its heading:
`docs/handbook/pictures/NAME.moyimg`, which tools/handbook_pictures.py
renders from the shell goldens' frames. After these pages comes the
Shortcuts page, generated from the console's key table
(`runtime/host/shortcuts.py`).

## Hello!
<!-- id=hello -->

### This console makes games
Moybyte plays games, and it makes them too. Every game on it was made by someone. Soon, one of them will be made by you.

<!-- moy=tip -->
Moy: Hi, I'm Moy, the console's own character. I'll pop up all through this book with tips.

Prefer a guided adventure? Moybyte Island walks you through making games, step by step (coming soon). Find it in [*Get Carts*](#getcarts).

### Everything is a cart
Games, apps, even wallpapers: on Moybyte each one is a cart. The games you make are carts too.

### How this book works
Learn walks you through the console, then helps you make your first game in five short chapters. Do has recipes: jumping, sparks, walls, a title screen. Look up has every word your game's code can use, each with a picture.

Try: Go to [Draw a hero](#hero) right now. You can come back here any time.

## Find your way
<!-- id=around -->

### Pick and go back
{key:ok} opens the card or row you're on. {key:back} goes one step back. You can't break anything by exploring, so feel free to look around.

### The Moy button
<!-- picture=moy -->
See Moy at the left end of the bar? That's the *Moy* button. {key:menu} opens it too. It has *Home*, *Tasks*, [*Settings*](#settings), *About*, *Sleep* and *Restart Moybyte*.

### Tasks
*Tasks* shows every game and app that's running. Jump to one, or close it. {key:tasks} opens it straight away.

### A card's menu
{key:more} on a card shows what else it can do, like *Duplicate* or *Delete*. Don't worry: deleting a game always asks first.

## The home
<!-- id=home -->

### Four tabs
The home is where every cart lives, on four tabs. *Games* are the games on the console. *Mine* are the ones you made or copied. *Apps* are the apps. *Make* is where you make games.

Try: Open *Mine*. Empty? Not for long.

### Play or make
Pick a card in *Games*, *Mine* or *Apps* and it plays or opens. Pick a card in *Make* and it opens in [the Editor](#editor), ready to change. *New* in *Make* starts a brand-new game.

### Find a game
Lots of games? Open the *Moy* menu on the home and pick *Search*. Type part of a name, and only the games that match stay.

## The desk
<!-- id=desk on=desk -->

### A desk
<!-- picture=desk -->
Your console has a big screen, so Moybyte is a desk: apps open in windows, and lots can be open at once. The icons down the side open them.

### Play and Make
The first icon, *Play*, fills the screen with your games. The arrow in its bar brings you back to the desk. *Make* opens the games you make, each in [the Editor](#editor).

### Windows
Drag a window by its top to move it. The buttons on its top row make it small, make it fill the screen, or close it.

## Play a game
<!-- id=playing -->

### Start a game
Pick a game in *Games*. It fills the whole screen, and the bar hides while you play.

### Touch controls
<!-- on=touch -->
<!-- picture=touch -->
The controls stand beside the game: a stick to move, *A* and *B* buttons, and a pause button.
<!-- /on -->

### The size of a game
<!-- on=desk -->
On a P4 console, *Settings*, *Game picture* has three choices. *Normal* is the usual size. *Sharp* is as big, with hard edges on every pixel. *Large* makes the picture as big as fits, a bit softer.
<!-- /on -->

### Pause and leave
{key:pause} pauses the game. *Resume* carries on, *Restart* starts again and *Quit* leaves.
<!-- on=desk -->
*Play in a window* moves the game into a window of its own, and *Options* has the volume.
<!-- /on -->
<!-- on=handheld -->
*Minimise* goes home and keeps the game just where you left it.
<!-- /on -->

### Your best scores
Games remember things for next time, like your best score. Some games give you badges, which *Achievements* in [*Settings*](#settings) keeps.

Try: Play *Star Catcher*. How many stars can you catch before you drop three?

## The apps
<!-- id=apps -->

### What each app does
[*Paint*](#paint): draw pictures. *My Art*: every picture you've drawn. [*Music*](#jukebox): radio and your own songs. *Storybook*: make stories from pictures. *Files*: your projects, pictures, notes and music. [*Get Carts*](#getcarts): find new carts. *Notes*: write notes and lists. *Calc*: a calculator. *Terminal*: type commands. *Appearance*: change how the whole console looks. *Handbook*: you're reading it.

### Where they are
<!-- on=handheld -->
They're on the home's *Apps* tab.
<!-- /on -->
<!-- on=desk -->
The icons down the side of the desk open them.
<!-- /on -->
*Appearance* also opens from [*Settings*](#settings), and *My Art* from *Paint*'s *Open...*.

## Paint and My Art
<!-- id=paint -->

### Draw
Pick a tool and a colour, then draw. The tools are *Pencil*, *Brush*, *Eraser*, *Fill*, *Shape*, *Spray*, *Pick* (grab a colour from your picture) and *Move*. Pick *Shape* again to switch between a line, a box and an oval.

### No Save button
Your drawing keeps itself as you draw. Oops? *Undo* takes back the last thing you did.

### Use your drawing
*More* has *New drawing*, *Use as wallpaper*, *Put in a game...* and *Put in a story...*. Your drawing is copied when you use it, so the one in *My Art* stays just as you drew it.

### My Art
*My Art* shows every drawing you've made. Open one in *Paint*, or make it your wallpaper.

Try: Draw Moy: a lavender blob with a notch in its top. Then make it your wallpaper.

## Music
<!-- id=jukebox -->

### Listen
The *Music* app plays radio stations over Wi-Fi, and the MP3 songs in the Music folder of your files. Leave the app and the music keeps playing. Its mark in the bar can pause it or stop it from anywhere.

### Make your own sounds
The dings and tunes for your games are made in the Editor. [Coins and a sound](#sound) shows you how.

## Editor Junior
<!-- id=junior on=desk -->

### Make a game with pictures
Editor Junior makes games with pictures instead of words. On the kids desk, *New game* starts a game in it. *Moy's Jump* opens in it too: every level after the first is missing a rule, and you get to add it.

### Its pages
The pictures down the left are its pages. *Rules* says what happens in the game. *Paint* draws its pictures. *Map* builds its levels. *Music* makes its song. *Undo* and *Redo* are under them.

### Try it as you go
Your game plays beside the pages, and every change starts it again. *Play* fills the screen with it. Stuck? Pick Moy in the corner for a hint.

### Grow
*Aa* writes a word under every picture. *Grow* opens the same game in [the Editor](#editor), as [blocks](#blocks) and code.

## The Editor
<!-- id=editor -->

### Start a game
The Editor is where games get made. Pick *New* and your new game opens here, already playing a tiny game. [Draw a hero](#hero) is the place to start.

### Its tabs
<!-- on=handheld -->
The tabs across the top are *Config*, *Blocks*, *Code*, *Sprites*, *Map*, *Scene* and *Music*.
<!-- /on -->
<!-- on=desk -->
The work is in five tabs: *Settings*, *Code*, *Art*, *World* and *Sound*. *Code* holds the blocks too.
<!-- /on -->

### Play, Undo and Redo
*Play* runs your game. *Undo* and *Redo* step back and forward through your changes, one at a time.

### No Save button
Every change is kept the moment you make it. There is nothing to forget.

### Help
{key:handbook} opens this book on the page for the tab you're on.

## Blocks
<!-- id=blocks tab=blocks -->

### Code without typing
Blocks are code you build by snapping pieces together. They come in groups: *When...*, *Control*, *Draw*, *Buttons*, *Variables*, *Lists*, *Sprite*, *Looks*, *Math*, *Sound* and *My Blocks*.

### Build a rule
Take a *When...* block, like *every frame (update)*. Put blocks inside it: an *if* from *Control*, holding *button right held* from *Buttons*. Change a number in a block and the game changes.

### Level up to code
<!-- on=desk -->
On a wide window, the Python your blocks make stands beside them, so you can read it.
<!-- /on -->
Type Python in *Code* and your game becomes a code game: from then on the blocks just show what it was. Changed your mind? *Undo* takes it back to blocks.

<!-- moy=cheer -->
Moy: Lots of people start with blocks and move to code later. Your game comes with you.

## Get Carts
<!-- id=getcarts -->

### New carts to try
*Get Carts* shows carts other people have made. It needs [Wi-Fi](#wifi). Each card says how big the cart is, or *On console* if you have it already.

### Get one
Open a cart to read about it, then pick *Get*. If it wants to do more than a game usually does, the console asks first: *Install*, or *No*. *Update* gets a newer copy, and *Remove* takes it off the console.

### On the kids desk
The kids desk doesn't show *Get Carts*. Ask a grown-up to switch to the *Grown-up desk* in [*Settings*](#settings).

## Settings
<!-- id=settings -->

### Open Settings
*Settings* is in the menu the *Moy* button opens ([Find your way](#around)). Pick a row to change it.

### What's there
[*Wi-Fi*](#wifi) and *Bluetooth* connect the console. *Appearance* changes its colours and wallpaper. *Text size*, *Volume* and *Brightness* do just what they say. *Name* is your console's name.

### Kids desk and grown-up desk
*Kids desk*, at the end of *Settings*, gives fewer apps and only the settings that can't change anything important. *Grown-up desk*, at the top of the kids desk's *Settings*, switches back. There's no password: it's a choice, not a lock.

### Set up again
*Set up again* runs the first-start steps once more: the look, Wi-Fi, the console's name, a password and the kids desk.

## Wi-Fi
<!-- id=wifi -->

### Join a network
Open *Settings*, then *Wi-Fi*, and pick your network. If it shows a lock, type its password and pick *Connect*. Not there? *Scan again* looks once more.

### From the bar
The Wi-Fi mark in the bar shows whether you're connected. Pick it to choose a network right there.

### On the kids desk
The kids desk keeps Wi-Fi out of *Settings*. Switch to the *Grown-up desk* first, then join.

## Updates
<!-- id=updates -->

### The newest Moybyte
Moybyte gets better with every update. Open *Settings*, and under *Updates* pick *Update online*. It needs [Wi-Fi](#wifi).

### Install it
When there's a new one, it says *Update available* and how big it is. Pick *Download*, then *Install*. The console restarts on the new one. While it says *Do not power off*, keep it switched on.

### Stable or beta
*Channel* picks *Stable*, the tested updates, or *Beta*, the newest ones first.
<!-- on=sd -->
*Update from SD card* installs an update copied onto the card.
<!-- /on -->
