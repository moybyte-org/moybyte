-- TINY BAG in Lua: walk about with the d-pad; A opens your bag, a page of
-- item grids that pauses the game (inventory.moy's in Python).

local x, y = 152, 112
s = ui.state {
  bag = ui.model { key = "id", id = "", tile = 0, count = 0 },
  chest = ui.model { key = "id", id = "", tile = 0, count = 0 },
}
ui.skin { panel = 32, focus = 35, item = 38, button = 41, ink = 7, dim = 6, focus_ink = 10, key = 14 }

local BAG = { { 1, 1 }, { 2, 3 }, { -1, 0 }, { 5, 2 }, { -1, 0 }, { 3, 1 }, { -1, 0 }, { -1, 0 } }
local CHEST = { { 4, 1 }, { -1, 0 }, { -1, 0 }, { 2, 1 } }

local function fill(name, items)
  local rows = {}
  for i, it in ipairs(items) do rows[i] = { id = name .. i - 1, tile = it[1], count = it[2] } end
  return rows
end

ui.action("move", "Move", function(a, b)      -- the two cells trade what they hold
  local ma, mb = s[a[1]], s[b[1]]
  local ra, rb = ma:at(a[2]), mb:at(b[2])
  local ta, ca = ra.tile, ra.count
  ma:update(ra.id, { tile = rb.tile, count = rb.count })
  mb:update(rb.id, { tile = ta, count = ca })
end, { takes = "cells" })

ui.page("bag", function()
  ui.popover("bag", { w = 120 }, function()
    ui.label("BAG", { align = "center" })
    ui.items("bag", { cols = 4, rows = 2, move = "move" })
    ui.label("CHEST", { align = "center" })
    ui.items("chest", { cols = 4, rows = 1, move = "move" })
  end)
end)

function _init()
  s.bag:set(fill("b", BAG))
  s.chest:set(fill("c", CHEST))
end

function _update(dt)
  if btnp("a") then ui.push("bag") return end
  if btn("left") then x = x - 2 end
  if btn("right") then x = x + 2 end
  if btn("up") then y = y - 2 end
  if btn("down") then y = y + 2 end
  x, y = math.max(0, math.min(x, 312)), math.max(0, math.min(y, 232))
end

function _draw()
  cls(col("dark_green"))
  for i = 0, 319, 32 do rect(i, 0, 1, 240, col("green")) end
  for j = 0, 239, 32 do rect(0, j, 320, 1, col("green")) end
  spr(0, x, y, 14)
  print("A: BAG", 4, 228, col("white"))
end
