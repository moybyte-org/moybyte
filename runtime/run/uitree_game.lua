-- A Lua game's pages (runtime/run/uitree.lua is the layer, loaded before this;
-- runtime/run/player_tree.py's GameTree a Python game's). The game keeps its
-- _init, _update and _draw: they are taken as the cart defines them, and the
-- run calls these in their place.
--
-- ui.push(NAME) from the game's code opens a page over the game; ui.pop()
-- there closes every page, and in a page's handler the one on top. A page
-- with world = "pause" (the default) holds the game: no _update, no _draw,
-- its world (moybyte.world) not stepped, its last frame kept under the page,
-- which takes the buttons; B closes it unless back = false. One with world = "run" leaves the game running, is
-- drawn over its frame in rect = { x, y, w, h } and takes no input.
--
-- A page is laid out and painted in the tick, into a layer of its own that
-- each frame drawn copies over the game's (moy_uitree.h's uit_run_page), so a
-- match's two consoles step it alike: in a match its presses are the two
-- players', a pass each, and what the pages hold is told to the match's world
-- check. Timers (ui.after) count the ticks' own time, a page open or not.

local I = ui._in
local BACK, stack, timers = I.BACK, I.stack, I.timers
local floor, concat = math.floor, table.concat

local own = {}                          -- the cart's _init, _update and _draw
local clock, us = 0, 0                  -- the ticks' time in ms, and the microseconds not yet in it
local framed, kept = false, false       -- the game has drawn a frame; the one under the page is kept

I.game(function() return clock end)

local function top() return stack[#stack] end
local function pausing()
  local p = top()
  return p ~= nil and BACK.pausing(p)
end
local function run(name, ...)
  if own[name] then I.as_handler("tick", own[name], ...) end
end

-- what the match compares, the front's part: the pages open and the timers pending
local function told()
  local t = {}
  for i, p in ipairs(stack) do t[i] = p.def.name end
  for _, x in ipairs(timers) do t[#t + 1] = x.at .. " " .. tostring(x.id) end
  return concat(t, "\n")
end

-- a pass of the page on top, and outside a match, whose passes are its presses', those that show
-- what it did: a focus moved, a state its handlers wrote
local function look(btnp, from)
  local again = BACK.page(top(), btnp, from)
  local wrote = I.run_queue()
  for _ = 1, 2 do
    if from == 1 or not (again or wrote) or not pausing() then return end
    again = BACK.page(top(), 0, 2)
    wrote = I.run_queue()
  end
end

-- the game's tick: its _update, then its world's step, whose handlers may open a page
local function play(dt)
  if own._update then own._update(dt) end
  BACK.step(true)
end

local drive = {}

function drive._init()
  I.seal()
  run("_init")
end

function drive._update(dt)
  us = us + floor(dt * 1000000 + 0.5)
  clock, us = clock + us // 1000, us % 1000
  I.start()
  local match, one, two = BACK.seats()
  local from = match > 0 and 1 or 0
  if framed and pausing() then
    BACK.step(false)                    -- the game's world stands still with it
    if not kept then kept = true; BACK.keep() end
    for seat = 1, match > 0 and two ~= 0 and 2 or 1 do
      if not pausing() then break end   -- the first player closed it
      look(seat == 1 and one or two, from)
    end
  else
    I.as_handler("tick", play, dt)
    if top() and not pausing() then BACK.page(top(), 0, from) end
  end
  -- the tick of each checkpoint's 32 it is told for (moy_match.h's MOY_MATCH_TOLD_LAG)
  if match % 32 == 28 then BACK.tell(match, told()) end
end

function drive._draw()
  if kept and pausing() then return BACK.over() end
  kept = false
  if own._draw then own._draw() end
  framed = true
  if pausing() then
    kept = true
    BACK.keep()
    if BACK.seats() == 0 then           -- (a match's first pass is its next tick's)
      look(0, 2)
    end
  end
  if top() then BACK.over() end
end

_draw, _layout = nil, nil               -- the layer's, an app's
setmetatable(_G, {
  __index = drive,
  __newindex = function(t, k, v)
    if drive[k] then own[k] = v else rawset(t, k, v) end
  end,
})
