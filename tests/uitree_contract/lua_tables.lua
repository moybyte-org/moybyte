-- The Lua layer's own tables, one fact a line, for tests/test_uitree_contract.py:
--
--   hostlua lua_tables.lua LAYER_FILE
--
-- OWN k|k.p true|false, CHILD p k, VERB v (every name the layer's `ui` table has). Its kinds and
-- props are the contract table's (the C check's) but where OWN and CHILD say the layer differs, and
-- its declarations' options, fields, takes and roles the engine's rules'.

ui = setmetatable({ CUT = 4 }, { __index = function() return function() end end })
moybyte = setmetatable({ log = function() end }, { __index = function() return function() end end })
W, H = 320, 240

local f = assert(io.open(arg[1], "r"))
local chunk = assert(load(f:read("a"), "=uitree.lua"))
f:close()
chunk()

local function keys(t)
  local out = {}
  for k in pairs(t) do out[#out + 1] = tostring(k) end
  table.sort(out)
  return out
end

local c = ui._contract()
for _, k in ipairs(keys(c.own)) do print("OWN " .. k .. " " .. tostring(c.own[k])) end
for _, p in ipairs(keys(c.child)) do print("CHILD " .. p .. " " .. c.child[p]) end
for _, v in ipairs(keys(ui)) do print("VERB " .. v) end
