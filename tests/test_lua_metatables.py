"""No Lua program reaches the metatable of an object C made.

A metatable's functions take for granted what only our own code hands them, and
`__gc` called by hand frees what the console still draws or writes. Each object
a program can hold answers `false` to getmetatable, and a value nested to
JSON's depth is written on a stack grown for it.
"""

from test_lua_roles import _run

HELD = """
SEEN = ""
function _init()
  local held = {
    moybyte = moybyte, http = moybyte.http.get("http://127.0.0.1:9/"),
    file = io.open("a.txt", "w"), layer = make_layer(8, 8).__c,
  }
  for _, k in ipairs({"file", "http", "layer", "moybyte"}) do
    SEEN = SEEN .. k .. "=" .. tostring(getmetatable(held[k])) .. " "
  end
end
function _draw() end
"""

DEEP = """
local function nest(n)
  local v = 7
  for i = 1, n do v = i % 2 == 0 and { v } or { [1.5] = v, k = i } end
  return v
end
local function same(a, b)
  if type(a) ~= "table" then return a == b end
  for k, v in pairs(a) do
    if not same(v, b[k] == nil and b[tostring(k)] or b[k]) then return false end
  end
  return true
end
function _init()
  -- a coroutine's stack is a new one, as small as a stack is
  SAME = tostring(coroutine.wrap(function()
    prefs.set("deep", nest(31))
    return same(nest(31), prefs.get("deep"))
  end)())
  OVER = tostring(pcall(prefs.set, "deep", nest(33)))
end
function _draw() end
"""


def test_a_program_reads_no_metatable_of_cs(tmp_path):
    _ws, lua = _run(tmp_path, HELD, ["files:documents", "http"])
    assert lua.get_global("SEEN") == "file=false http=false layer=false moybyte=false "


def test_a_value_nested_to_jsons_depth_is_written_and_read(tmp_path):
    _ws, lua = _run(tmp_path, DEEP, ["prefs"])
    assert (lua.get_global("SAME"), lua.get_global("OVER")) == ("true", "false")
