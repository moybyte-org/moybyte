-- SRAM Grow: a Lua run whose heap grows past the board's internal SRAM
-- floor into PSRAM and keeps what it took, for the starts under a grown
-- heap (tests/glass/test_sram.py). With its config's `net` set (SRAM Grow
-- Net, which has the multiplayer permission) it then opens a radio port as
-- a multiplayer cart does; an open that fails ends the run with its error.
hold = {}
grown = 0
GROW = 512 * 1024
net = nil
function _update()
  if grown < GROW then
    for i = 1, 32 do
      hold[#hold + 1] = string.rep("s", 2000) .. #hold
      grown = grown + 2000
    end
  elseif net == nil and cfg("net", 0) == 1 then
    local h, err = moybyte.dev_open("net", "port=42 from=any")
    if not h then error("radio: " .. tostring(err)) end
    net = h
  end
end
function _draw()
  cls(1)
  print(math.floor(grown / 1024) .. "K", 4, 4, 7)
end
