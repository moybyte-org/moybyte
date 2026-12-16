# Start here

The Handbook's first part (runtime/apps/handbook_app.py shows it;
tools/handbook_build.py builds it into the console): what a new player meets
on the console, a page a thing, before the game-making chapters
(`docs/handbook/first_game.md`). The shape is that file's; these pages have
words and no code. A word between single stars is a name the console shows
(an app, a tab, a menu row, a button or a key): the page shows it without the
stars, and tests/test_handbook.py fails a name the console has no text for.
A page's words link to another page as `[words](#id)`, its id the other
page's: the page shows the words as a link that opens it. A step shows a
frame of the console with `<!-- picture=NAME -->` under its heading:
`docs/handbook/pictures/NAME.moyimg`, which tools/handbook_pictures.py
renders from the shell goldens' frames.
The console is one book on every board, so a page says where a board
differs: "on a desk" is a big screen's windows (the P4 boards), "on a small
screen" one thing at a time (the T-Deck, the CoreS3, the Guition S3).
After these pages comes the Shortcuts page, generated from the console's key
table (`runtime/host/shortcuts.py`).

## Welcome
<!-- id=hello -->

### What Moybyte is
Moybyte is a console for playing games and for making your own. Every game, app and wallpaper on it is a cart. The games you make are carts too, and they play on every Moybyte.

### How to use this book
Each chapter scrolls from top to bottom as numbered steps. Jump between steps with PgUp and PgDn (Q and E on a T-Deck, L and R on a gamepad). To find a word, type it in *Search the book* over the list of pages. *Learn* teaches you the console and your first game, *Do* has game recipes, and *Look up* lists cheat sheets and every word a game's code can use.

## Find your way
<!-- id=around -->

### Pick and go back
Tap a card or a row to open it. The arrow at the left of the bar at the top goes one step back. With keys, Back is *Esc* (on a T-Deck *Backspace*, on a gamepad *B*).

### The Moy button
<!-- picture=moy -->
The *Moy* button at the left of the bar opens the system menu. In it: *Home*, *Tasks*, [*Settings*](#settings), *About*, *Sleep* and *Restart Moybyte*. The console's own key opens it too: *Super* on a keyboard, *Mic* on a T-Deck, *Start* on a gamepad.

### Tasks
*Tasks* shows the games and apps that are running. Switch to one, or close it. Holding the console's own key down opens it too.

### A card's menu
Press and hold a card to see what else it can do, such as *Duplicate* or *Delete*. With keys it is *M*, on a gamepad *X*. Deleting a game always asks first.

## The desk
<!-- id=desk -->

### A desk
<!-- picture=desk -->
On a big screen, such as the P4 boards, Moybyte is a desk: apps open in windows and several can be open at once. The icons down the side open them.

### Play and Projects
The first icon, *Play*, fills the screen with the games, as a console does. The arrow in its bar goes back to the desk. *Projects* opens the games you make, in a window, each in [the Editor](#editor).

### Windows
Drag a window by its top to move it. The buttons in its top row make it small, make it fill the screen, and close it.

## The home
<!-- id=home -->

### Four tabs
The home has four tabs. *Games* are the games on the console. *Mine* are the ones you made or copied. *Apps* are the apps. *Make* is where you make games.

### Play or make
A tap on a card in *Games*, *Mine* or *Apps* plays it or opens it. A tap on a card in *Make* opens it in [the Editor](#editor), to change it. *New* in *Make* starts a new game.

### Find a game
On the home, the system menu has *Search*. Type part of a game's name and only the games that match stay on the home.

## Play a game
<!-- id=playing -->

### Start a game
Tap a game in *Games*. It fills the screen and the bar goes away while it plays.

### Touch controls
<!-- picture=touch -->
On a screen you touch, the controls stand beside the game: a stick to move, *A* and *B*, and a pause button.

### Pause and leave
The console's own key, or the pause button, pauses the game. *Resume* goes on, *Restart* starts it again and *Quit* leaves it. On a desk *Play in a window* puts the game in a window, and *Options* has the volume. On a small screen *Minimise* keeps the game where it is and goes home.

### Your best scores
A game keeps what it saves, such as your best score, for the next time you play it. Some games give you badges, which *Achievements* in [*Settings*](#settings) keeps.

## The apps
<!-- id=apps -->

### What each app does
[*Paint*](#paint): draw pictures. *My Art*: all your drawings. [*Music*](#jukebox): listen to the radio and your songs. *Storybook*: make stories from slides. *Files*: your projects, pictures, notes and music. [*Get Carts*](#getcarts): find carts other people made. *Notes*: write notes and lists. *Calc*: a calculator. *Terminal*: type commands. *Handbook*: this book.

### Where they are
On the home they are on the *Apps* tab; on a desk the icons down the side open them. *Appearance* opens from [*Settings*](#settings), and *My Art* from *Paint*'s *Open...*.

### The kids desk
On the kids desk the apps are *Paint*, *Music*, *My Art* and *Handbook*. A grown-up turns it on and off in [*Settings*](#settings).

## Paint and My Art
<!-- id=paint -->

### Draw
Pick a tool and a colour, then draw with your finger, the mouse or the keys. The tools are *Pencil*, *Brush*, *Eraser*, *Fill*, *Shape*, *Spray*, *Pick* (take a colour from the picture) and *Move*. Tap *Shape* again for a line, a box or an oval.

### It keeps itself
There is no Save: your drawing is kept as you draw. Undo takes back the last thing you did.

### Use your drawing
*More* has *New drawing*, *Use as wallpaper*, *Put in a game...* and *Put in a story...*. Your drawing is copied when you use it, so it stays as you drew it.

### My Art
*My Art* shows all your drawings. Open one in *Paint*, or make it your wallpaper.

## Music
<!-- id=jukebox -->

### Listen
The *Music* app plays radio stations over Wi-Fi, and the MP3 songs in the Music folder of your files. The music goes on playing when you leave the app. Its mark in the bar at the top has the buttons to pause or stop it from anywhere.

### Make your own sounds
Sounds and songs for your games are made in the Editor: its *Music* tab on a small screen, the *Sound* tab on a desk. [*Add a sound*](#sound) in *Learn* shows how.

## Editor Junior
<!-- id=junior -->

### A first game for young makers
Editor Junior makes games with pictures instead of words. It is on the desk's big screen. On the kids desk, *New game* in *Make* or *Projects* starts a game in it. *Moy's Jump* opens in it too: each level after the first is missing a rule for you to add. The last step of the first start, *Make a game*, makes your own copy of it.

### Its pages
The pictures down the left are its pages. *Rules* says what happens in the game. *Paint* draws its pictures. *Map* builds its levels. *Music* makes its song. *Undo* and *Redo* are under them.

### Try it
Your game plays beside the pages, and every change starts it again. *Play* fills the screen with it. Moy in the corner shows what to do next: tap Moy for a hint.

### Grow
*Aa* writes a word under every picture. *Grow* opens the same game in [the Editor](#editor), as [blocks](#blocks) and code.

## The Editor
<!-- id=editor -->

### Start a game
Open *Make*, or *Projects* on a desk, and pick *New*. Your new game opens in the Editor, and it already plays. [*Draw a hero*](#hero) in *Learn* is the place to start.

### Its tabs
On a small screen the tabs across the bar are *Config*, *Blocks*, *Code*, *Sprites*, *Map*, *Scene* and *Music*. On a desk the same work is in five tabs: *Settings*, *Code*, *Art*, *World* and *Sound*. *Code* holds the blocks too.

### Play, Undo and Redo
*Play* in the bar runs your game; *Stop* ends it. On a desk it plays beside your work. *Undo* and *Redo* walk back and forward through your changes, one at a time.

### It saves itself
There is no Save button: every change is kept as you make it.

### Help
*Help* in the bar on a desk, or *Handbook* in the system menu on a small screen, opens this book on the page for the tab you are on.

## Blocks
<!-- id=blocks -->

### Blocks are code
A game made of blocks is a program you build without typing. The groups are *When...*, *Control*, *Draw*, *Buttons*, *Variables*, *Lists*, *Sprite*, *Looks*, *Math*, *Sound* and *My Blocks*.

### Build a rule
Take a *When...* block, such as *every frame (update)*. Put blocks inside it: an *if* from *Control*, with *button right held* from *Buttons*. Change a number in a block to change what it does.

### From blocks to code
On a wide desk the Python your blocks make stands beside them, to read. Typing Python in *Code* makes it a code game, and the blocks only show what it was from then on. *Undo* takes it back to blocks.

## Get Carts
<!-- id=getcarts -->

### Find new carts
*Get Carts* shows the carts other people have made. It needs Wi-Fi. Each card says how big the cart is, or *On console* if you have it already.

### Get one
Open a cart to read about it, then pick *Get*. If it asks to use more than a game does, the console asks first: *Install*, or *No*. *Update* gets a newer copy, and *Remove* takes it off the console.

### On the kids desk
The kids desk does not show *Get Carts*. A grown-up can turn on the *Grown-up desk* in [*Settings*](#settings) to use it.

## Settings
<!-- id=settings -->

### Open Settings
*Settings* is in the system menu, which the *Moy* button opens ([Find your way](#around)). Pick a row to change it.

### What is there
[*Wi-Fi*](#wifi) and *Bluetooth* connect the console. *Appearance* changes its theme, colours and wallpaper. *Text size*, *Volume* and *Brightness* are sliders and choices. *Name* is the console's name.

### Kids desk and grown-up desk
*Kids desk*, at the end of *Settings*, gives a child fewer apps and only the settings that change nothing important. *Grown-up desk*, at the top of the kids desk's *Settings*, turns it off. There is no password: it is a choice, not a lock.

### Set up again
*Set up again* runs the first start's steps once more: the look, Wi-Fi, the console's name, a password and the kids desk.

## Wi-Fi
<!-- id=wifi -->

### Join a network
Open *Settings*, then *Wi-Fi*. Pick your network from the list. If it shows a lock, type its password and pick *Connect*. *Scan again* looks for networks once more.

### From the bar
The Wi-Fi mark in the bar at the top shows whether the console is connected. Tap it to pick a network there.

### On the kids desk
The kids desk keeps Wi-Fi out of *Settings*. Turn on the *Grown-up desk* first, then join.

## Updates
<!-- id=updates -->

### Get the newest Moybyte
Moybyte gets better with each update. Open *Settings*, and under *Updates* pick *Update online*. It needs [Wi-Fi](#wifi).

### Install it
If there is a new one, it says *Update available* and its size. Pick *Download*, then *Install*. The console restarts on the new one. Keep it powered while it says *Do not power off*.

### Stable or beta
*Channel* chooses *Stable*, the tested updates, or *Beta*, the newest ones first. *Update from SD card* installs an update copied onto the card.

## Keys on each console
<!-- id=boards -->

### Touch screens
On the P4 boards and the Guition S3 you tap. Hold a card for its menu. The arrow in the bar goes back and the *Moy* button opens the system menu. A game shows touch controls beside it. A Bluetooth keyboard paired in *Settings* works too, and on the P4 boards a USB keyboard or mouse.

### T-Deck
The trackball moves and its press picks. *Backspace* goes back (in text *Mic*+*Backspace*). *Mic* is the console's key: tap it for the menu or the pause card, hold it for *Tasks*. *Q* and *E* step through tabs, and *M* opens a card's menu.

### CoreS3 with its gamepad
The pad moves, *A* picks and *B* goes back. *Start* is the console's key: tap it for the menu or the pause card, hold it for *Tasks*. *Select* with *A* opens a card's menu, *Select* with left and right steps through tabs, and *Select* with *Start* plays your game in the Editor.

### Keyboards and gamepads
On a keyboard *Super* is the console's key (in a browser *Alt*), *Esc* goes back, *Enter* picks and *F1* opens this book. On a gamepad *Start* is the console's key, *A* picks and *B* goes back. [*Shortcuts*](#shortcuts), the next page, has every key.
