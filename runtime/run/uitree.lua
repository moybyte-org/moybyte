-- The UI tree API for Lua apps (docs/app_api_v1.md §3):
-- an app declares typed state, label tables, derives, named actions and hooks
-- at its top level, and registers each page as a build function that
-- describes nodes and reads no state. The rules a declaration and a build
-- are held to are the C engine's (native/moy_uitree/moy_uitree_check.h:
-- uit_check_decl, every front's, and the contract's prop check): this layer
-- marshals what an app declared into them at the call that declares it and
-- raises what they refuse, as every mistake is raised, with a code, the app's
-- file and line, the fix, and what was expected and found. Its back end, uitree_engine.lua, lowers each built page into the C
-- engine (native/moy_uitree), which lays it out, draws it, moves focus and
-- hands back what the user did.
--
-- The Player loads this chunk, then the back end, ahead of a cart that
-- declares the extension "moybyte.uitree" (runtime/run/lua_ext.py) and
-- installs its `ui`. tools/uitree_lua_check.py runs
-- it alone over a stub engine in a host Lua with `debug`, where `ui._check`
-- builds every page.

local T = {}
local HAS_DEBUG = type(debug) == "table" and type(debug.getinfo) == "function"

local DECL, V, NAMES, LABELS, ACTIONS, PAGES, PAGE_ORDER = {}, {}, {}, {}, {}, {}, {}
local DOCS = {}          -- a document state's view, by its name (doc_view)
local ACTION_ORDER = {}     -- the actions' and hooks' names in the order they are declared
local DERIVES, KEYMAP = {}, {}   -- DERIVES: the derives in the order they are declared
-- the back end (uitree_engine.lua), over the C engine: frame(p) builds page p where it holds no
-- tree, draws it and queues what the user did; derived(name) a derive's value, holds(name)
-- whether an action's when= holds, due(name) a work's due=, text(src) a template's text now,
-- each computed by the engine over the state the handlers wrote so far; the checker's
-- declare() makes the store (every declaration compiled) and check(p) lowers page p into it
-- (every template and condition compiled), answering the engine's dump; tick(p) is each tick's, page p shown
local BACK = {}
local KEYS_ON = {}          -- a key -> { name, unit } of each action that answers it
local WORKS = {}            -- the works in the order they are declared (ui.work)
local SYS = { focus = "" }
local APP = nil
local stack, queue, timers, posted = {}, {}, {}, {}
local building, parent, in_handler, ROWCTX = nil, nil, nil, nil
local frame_no, GEN, sealed = 0, 0, false
-- what the back end and the commands share: the id focus is on after the
-- last frame, a focus a handler asked for
local R = { focused = nil, pending_focus = nil }
local VER = {}              -- a state's writes, counted: the C back end pushes what moved
local STATE_AT = {}
T.stats = { builds = 0, frames = 0, handlers = 0 }

-- -- errors ------------------------------------------------------------------------

-- the first stack frame outside this file, as "file:line"; no debug library is
-- needed: error()'s own position prefix is read at each level. The Player names
-- a cart's main chunk "cart"; it is main.lua to its author.
local function where()
  for l = 2, 60 do
    local _, m = pcall(error, "", l)
    if type(m) == "string" and m ~= "" and not m:find("uitree%.lua:") then
      m = m:gsub(":%s*$", "")
      return (m:gsub("^cart:", (rawget(_G, "UI_MAIN") or "main.lua") .. ":"))
    end
  end
  return "?"
end

-- error[CODE] WHERE: WHAT; fix: FIX (expected E, found F). The fix comes before
-- expected and found: the console cuts a cart's error at about 200 characters.
-- a code's fix where its site names none: every error says what to do
local FIXES = {
  A01 = "name an action declared with ui.action", A02 = "declare takes = \"row\", or hand it what it takes",
  A10 = "call ui.after from a handler or the opened hook",
  B01 = "bind it: a template \"{name}\" or a condition", B02 = "write state in a handler",
  B03 = "declare it at the top level of the app", D04 = "ui.app(\"TITLE\", { icon = \"...\" })",
  N01 = "a prop the node has", N02 = "a key per node: key = \"...\"",
  N03 = "rows at the page's level, and the row's parts in its body", N04 = "the verb or prop the error names",
  N08 = "a node's key on the page shown", O04 = "when and off on the action",
  P01 = "ui.page(NAME, BUILD) for it", P04 = "arg names a ui.row_of state",
  P05 = "Back leaves the app; ui.pop() closes a page ui.push() opened", S01 = "declare it in ui.state",
  S02 = "a value of the field's type", S03 = "replace the whole value", S04 = "a declared field",
  S05 = "a table of the declared fields", S06 = "write state in a handler",
  S09 = "write the names the derive reads", S13 = "ui.opt(...) for a value that may be absent",
  T02 = "a system value: @desk, @handheld, @tall, @wide or @focus",
  T03 = "read a field of a record or a row_of",
  X01 = "report it: the layer missed a check",
}

local function fail(code, at, what, expected, found, fix)
  local msg = "error[" .. code .. "] " .. (at or where()) .. ": " .. what
  fix = fix or FIXES[code]
  if fix then msg = msg .. "; fix: " .. fix end
  if expected then msg = msg .. " (expected " .. expected .. (found and ", found " .. found or "") .. ")"
  elseif found then msg = msg .. " (found " .. found .. ")" end
  error(msg, 0)
end

local function q(s) return "'" .. tostring(s) .. "'" end

local function describe(v)
  local t = type(v)
  if v == nil then return "nil" end
  if t == "boolean" then return "the bool " .. tostring(v) end
  if t == "number" then return (math.type(v) == "integer" and "the int " or "the number ") .. tostring(v) end
  if t == "string" then return "the text \"" .. v .. "\"" end
  if t == "function" then return "a function" end
  return "a table"
end

-- the engine's declaration and build rules (moy_uitree_check.h's uit_check_decl):
-- __moy_uitree_rule(rule, packed) answers nil, or the code and message
local RULE = __moy_uitree_rule
__moy_uitree_rule = nil
if RULE == nil then
  fail("E00", "load", "the UI tree's rules are not in this build", "a build with native/moy_uitree", "none")
end

-- the engine's run rules (moy_uitree_check.h's uit_check_run), asked with no store:
-- __moy_uitree_run(running, op, flags, name) answers nil, or the code and message
local RUN = __moy_uitree_run
__moy_uitree_run = nil
-- __moy_uitree_doc(text, lang) makes a document (native/moycore/moycore_uitree.h), nil in a
-- build without the engine
local DOC_NEW = __moy_uitree_doc
__moy_uitree_doc = nil
-- what runs (uit_run) and what it does: the store answers each by them (BACK.gate)
local RUN_NONE, RUN_HANDLER, RUN_BUILD = 0, 1, 2
local OP_WRITE, OP_READ, OP_COMMAND, OP_ASK, OP_POST, OP_PICTURE = 0, 1, 2, 3, 4, 5

-- op `op` on `k` (a state's name, or a command's) now, as the app's store answers it: its
-- refusal raised at `at`
local function gate(op, k, at)
  local code, what, expected, found, fix = BACK.gate(op, k)
  if code then fail(code, at, what, expected ~= "" and expected or nil, found ~= "" and found or nil, fix) end
end

-- a handler entered (its label) or left (nil): the store runs it
local function handling(label)
  in_handler = label
  BACK.runs(label and RUN_HANDLER or RUN_NONE)
end

-- a declared type's name as the rules name it
local function tkind(v)
  if v.opt then return "opt" end
  return v.t == "rowof" and "row_of" or v.t
end

-- `v` packed for the rules: a class letter and its text (moy_uitree_check.h)
local pk
pk = function(v, out)
  local t = type(v)
  if v == nil then out[#out + 1] = "z"
  elseif t == "boolean" then out[#out + 1] = v and "b1" or "b0"
  elseif t == "number" then out[#out + 1] = (math.type(v) == "integer" and "i" or "n") .. tostring(v)
  elseif t == "string" then out[#out + 1] = "t" .. v
  elseif t == "function" then out[#out + 1] = "f"
  elseif t == "table" and type(rawget(v, "t")) == "string" and getmetatable(v) ~= nil then out[#out + 1] = "T" .. tkind(v)
  elseif t == "table" then
    local n, ks = #v, {}
    for k in pairs(v) do ks[#ks + 1] = k end
    if n == #ks then
      out[#out + 1] = "l" .. n
      for i = 1, n do pk(v[i], out) end
    else
      table.sort(ks, function(a, b) return tostring(a) < tostring(b) end)
      out[#out + 1] = "d" .. #ks
      for _, k in ipairs(ks) do out[#out + 1] = "t" .. tostring(k); pk(v[k], out) end
    end
  else out[#out + 1] = "x" .. tostring(v) end
end

-- the engine's rule `name` over the values given: its refusal raised at `at`
local function rule(name, at, ...)
  local out, args = {}, table.pack(...)
  for i = 1, args.n do pk(args[i], out) end
  out[#out + 1] = ""
  local code, what, expected, found, fix = RULE(name, table.concat(out, "\30"))
  if code then fail(code, at, what, expected ~= "" and expected or nil, found ~= "" and found or nil, fix) end
end

-- the arity of a handler as the rules take it: its parameters, -1 a vararg, nil where unknown
local function arity(fn)
  if not HAS_DEBUG or type(fn) ~= "function" then return nil end
  local info = debug.getinfo(fn, "u")
  return info.isvararg and -1 or info.nparams
end

-- -- images: where the engine finds a picture --------------------------------------
--
-- An image value names a picture the engine finds, decodes, keeps and veils, the app running no
-- code for it (the C picture body, native/moy_uitree/moy_uitree.h): image.store("KIND/NAME") a
-- drawing in the console's store (read through the files the app holds, its own kind alone),
-- image.own("KEY") one the app puts (ui.pictures), image.cart(PATH) a cart's cover (the shell's
-- cover cache, which no Lua app holds: it shows its icon). A value is whole, one per picture, so
-- == compares them; tostring is its text, "kind:key", the engine's.
local ImageMT = {}
ImageMT.__tostring = function(v) return v.kind .. ":" .. v.key end
ImageMT.__newindex = function() error("an image value is whole; write a new one", 2) end
local IMAGES = setmetatable({}, { __mode = "v" })
local function image_of(kind, key)
  local text = kind .. ":" .. key
  local v = IMAGES[text]
  if v == nil then
    v = setmetatable({}, ImageMT)
    rawset(v, "kind", kind)
    rawset(v, "key", key)
    IMAGES[text] = v
  end
  return v
end

local function sorted_keys(t, pre)
  local ks = {}
  for k in pairs(t) do ks[#ks + 1] = (pre or "") .. tostring(k) end
  table.sort(ks)
  return ks
end

-- the nearest of `names` to `k`: a shared prefix or one edit apart
local function near(k, names)
  local best, bd = nil, 3
  for _, n in ipairs(names) do
    local d
    if n:sub(1, 3) == k:sub(1, 3) and #k > 2 then d = 1
    elseif math.abs(#n - #k) <= 1 then
      d = 0
      local i, j = 1, 1
      while i <= #n and j <= #k do
        if n:sub(i, i) ~= k:sub(j, j) then
          d = d + 1
          if #n > #k then i = i + 1 elseif #k > #n then j = j + 1 else i, j = i + 1, j + 1 end
        else i, j = i + 1, j + 1 end
      end
      d = d + (#n - i + 1) + (#k - j + 1)
    end
    if d and d < bd then best, bd = n, d end
  end
  return best
end

local function no_build(what, at)
  if building then
    fail("B03", at, what .. " inside the build of " .. q(building), "declarations at the module's top level",
         "a build", "declare it at the top level, beside ui.state")
  end
end

-- -- the trace: a ring of events and writes --------------------------------------

local RING, RING_N, ring_at = {}, 400, 0
local function stamp()
  local ms = frame_no * 1000 // 30
  return string.format("%02d:%02d:%02d.%03d", ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
end
local TRACE_OFF = false     -- a work's step: its writes are counted in its run's line
-- `beat`: a line of a timer that arms itself again, which the console's log keeps none of
local function trace(kind, name, detail, beat)
  if TRACE_OFF and kind == "state" then return end
  local line = string.format("%s  %-6s  %-8s %s", stamp(), kind, name, detail or "")
  ring_at = ring_at % RING_N + 1
  RING[ring_at] = line
  if not beat and moybyte and moybyte.log then moybyte.log(6, "[trace] " .. line) end
end
function T.trace_dump()
  local out = {}
  for i = 1, RING_N do
    local l = RING[(ring_at + i - 1) % RING_N + 1]
    if l then out[#out + 1] = l end
  end
  return out
end

-- -- types -------------------------------------------------------------------------

local EnumMT, RecordMT, ModelDeclMT, RowOfMT, ModelMT, TypeMT = {}, {}, {}, {}, {}, {}
ModelMT.__index = ModelMT
local BOOL, INT, NUM, TEXT = { t = "bool" }, { t = "int" }, { t = "number" }, { t = "text" }

local function tname(ty)
  local s
  if ty.t == "enum" then
    local v = ty.values
    s = #v > 6 and "an enum of " .. #v .. " values (" .. v[1] .. ", " .. v[2] .. ", ..., " .. v[#v] .. ")"
        or "an enum (" .. table.concat(v, ", ") .. ")"
  elseif ty.t == "rowof" then s = "a row of " .. q(ty.model)
  else
    s = ({ bool = "a bool", int = "an int", number = "a number", text = "a text", record = "a record",
           model = "a model", image = "an image", doc = "a document" })[ty.t]
  end
  return s .. (ty.opt and " (optional)" or "")
end

local function zero(ty)
  if ty.t == "bool" then return false elseif ty.t == "int" then return 0
  elseif ty.t == "number" then return 0.0 elseif ty.t == "text" then return "" end
  return nil
end

function T.enum(...)
  local at = where()
  local args = table.pack(...)
  local o = {}
  if type(args[args.n]) == "table" then o = args[args.n]; args.n = args.n - 1 end
  local values, set = {}, {}
  for i = 1, args.n do values[i] = args[i] end
  rule("enum", at, values, o)
  for _, v in ipairs(values) do set[v] = true end
  return setmetatable({ t = "enum", values = values, set = set, init = o.init }, EnumMT)
end

local typeof, words_of
local function field_types(t, what, at)
  local fields, order = {}, {}
  for k, v in pairs(t) do
    local ty = typeof(v, what, at, k)
    fields[k] = ty
    order[#order + 1] = k
  end
  table.sort(order)
  return fields, order
end

-- an optional: absent until written, nothing in a template, false in a
-- condition, nil to a handler
function T.opt(v)
  local ty = typeof(v, "ui.opt", where(), "value")
  local c = {}
  for k, x in pairs(ty) do c[k] = x end
  c.opt = true
  return setmetatable(c, getmetatable(ty) == EnumMT and EnumMT or TypeMT)
end

function T.record(t)
  local at = where()
  if type(t) ~= "table" or getmetatable(t) then fail("N01", at, "ui.record takes a table", "ui.record { who = \"\", ... }", describe(t)) end
  local fields, order = field_types(t, "ui.record", at)
  return setmetatable({ t = "record", fields = fields, order = order }, RecordMT)
end

function T.model(t)
  local at = where()
  if type(t) ~= "table" then rule("model", at, nil, {}) end
  local key = t.key
  local rest = {}
  for k, v in pairs(t) do if k ~= "key" then rest[k] = v end end
  local fields, order = field_types(rest, "ui.model", at)
  local kinds = {}
  for k, ty in pairs(fields) do kinds[k] = tkind(ty) end
  rule("model", at, key, kinds)
  return setmetatable({ t = "model", key = key, fields = fields, order = order }, ModelDeclMT)
end

-- an image state or field: nil, no picture, until written (its zero); a value is ui.image.store/own/cart's
T.IMAGE = setmetatable({ t = "image", opt = true }, TypeMT)

T.image = {}
function T.image.store(path)
  if type(path) ~= "string" or select(2, path:gsub("/", "")) ~= 1 or path:find("^/") or path:find("/$") then
    fail("S02", where(), "ui.image.store(" .. describe(path) .. "): a store path is KIND/NAME", "KIND/NAME", describe(path),
         "ui.image.store(\"drawings/Cat\")")
  end
  return image_of("store", path)
end
local function image_key(verb, key)
  if type(key) ~= "string" or key == "" then
    fail("S02", where(), "ui.image." .. verb .. " takes a non-empty text", "a text", describe(key),
         "ui.image.own(\"KEY\") for one the app puts, ui.image.cart(cart.path) for a cart's cover")
  end
  return key
end
function T.image.own(key) return image_of("own", image_key("own", key)) end
function T.image.cart(path) return image_of("cart", image_key("cart", path)) end

-- the app's own pictures, which image.own(KEY) names: bytes the engine decodes (a cover PNG or a
-- .moyimg, e.g. read from the cart's own files), an indexed drawing in the console's 64 colours
-- (w, h, pixels: a string of w * h indices), or one the app draws when the engine asks (render =
-- function(w, h) answering a make_layer layer of that size, nil where it cannot; clear = true
-- leaves out its corner's colour). A put or a drop runs in a handler (S06).
local PICS = {}
local BACK_PICS = { moved = nil }       -- the back end's: a picture's source moved
local function pic_moved(text) if BACK_PICS.moved then BACK_PICS.moved(text) end end
local function in_a_handler(verb, key)
  gate(OP_PICTURE, "ui.pictures." .. verb .. "(" .. describe(key) .. ")", where())
end
T.pictures = {}
function T.pictures.put(key, o)
  in_a_handler("put", key)
  local at = where()
  if type(key) ~= "string" or key == "" or type(o) ~= "table" then
    fail("S02", at, "ui.pictures.put takes a key and a table", "(KEY, { data = ... })", describe(key))
  end
  local forms = (o.data ~= nil and 1 or 0) + (o.pixels ~= nil and 1 or 0) + (o.render ~= nil and 1 or 0)
  if forms ~= 1 then
    fail("S02", at, "ui.pictures.put(" .. q(key) .. "): bytes (data =), an indexed drawing (w =, h =, pixels =) or a drawer (render =)",
         "one of them", forms .. " of them")
  end
  if o.clear ~= nil and (o.clear ~= true or o.render == nil) then
    fail("S02", at, "ui.pictures.put(" .. q(key) .. "): clear = true is a drawn picture's (render =)", "clear = true beside render =",
         describe(o.clear))
  end
  if o.pixels ~= nil then
    if math.type(o.w) ~= "integer" or math.type(o.h) ~= "integer" or type(o.pixels) ~= "string" or #o.pixels ~= o.w * o.h then
      fail("S02", at, "ui.pictures.put(" .. q(key) .. "): pixels are w * h palette indices", "a text of w * h bytes",
           "w=" .. tostring(o.w) .. " h=" .. tostring(o.h))
    end
    PICS[key] = { w = o.w, h = o.h, pixels = o.pixels }
  elseif o.render ~= nil then
    if type(o.render) ~= "function" then
      fail("S02", at, "ui.pictures.put(" .. q(key) .. "): render = is a function of (w, h)", "a function", describe(o.render))
    end
    PICS[key] = { render = o.render, clear = o.clear == true }
  else
    if type(o.data) ~= "string" then
      fail("S02", at, "ui.pictures.put(" .. q(key) .. "): data = is the picture's bytes", "a text", describe(o.data))
    end
    PICS[key] = { data = o.data }
  end
  pic_moved("own:" .. key)
end
function T.pictures.drop(key)
  in_a_handler("drop", key)
  PICS[key] = nil
  pic_moved("own:" .. tostring(key))
end
-- the store file image.store(path) names was written: its pictures go, and a card showing it reads
-- the file again
function T.pictures.changed(path)
  if type(path) ~= "string" or select(2, path:gsub("/", "")) ~= 1 then
    fail("S02", where(), "ui.pictures.changed(" .. describe(path) .. "): a store path is KIND/NAME", "KIND/NAME", describe(path))
  end
  pic_moved("store:" .. path)
end

-- a text document the engine owns: its buffer, caret, selection, undo and view (Documents,
-- docs/app_api_v1.md); a handler changes it by its verbs, ui.text_editor shows it
function T.doc(text, lang)
  local at = where()
  lang = lang or "plain"
  rule("doc", at, lang)
  if text ~= nil and type(text) ~= "string" then fail("N01", at, "ui.doc's text is " .. describe(text), "a text", describe(text)) end
  return setmetatable({ t = "doc", text = text or "", lang = lang }, TypeMT)
end

function T.row_of(model)
  rule("row_of", where(), model)
  return setmetatable({ t = "rowof", model = model }, RowOfMT)
end

-- the type of the value `v` that `what` ("ui.state", "ui.record", ...) declares as `name`
function typeof(v, what, at, name)
  local tv = type(v)
  if type(name) == "string" and (tv == "boolean" or tv == "number" or tv == "string") then
    return tv == "boolean" and BOOL or tv == "string" and TEXT or math.type(v) == "integer" and INT or NUM
  end
  rule("type", at, what, name, v)
  local mt = getmetatable(v)
  if mt == EnumMT or mt == RecordMT or mt == ModelDeclMT or mt == RowOfMT or mt == TypeMT then return v end
  fail("S13", at, what .. " " .. q(name) .. " has no type", nil, nil, "check the app on the host")
end

-- does v suit ty? nil, or a description of what was found
local function mismatch(ty, v)
  if v == nil and ty.opt then return nil end
  local t = ty.t
  if t == "bool" then return type(v) ~= "boolean" and describe(v) or nil end
  if t == "int" then return math.type(v) ~= "integer" and describe(v) or nil end
  if t == "number" then return type(v) ~= "number" and describe(v) or nil end
  if t == "text" then return type(v) ~= "string" and describe(v) or nil end
  if t == "enum" then return (type(v) ~= "string" or not ty.set[v]) and describe(v) or nil end
  if t == "image" then return v ~= nil and getmetatable(v) ~= ImageMT and describe(v) or nil end
  return describe(v)
end

-- a row or a record written whole: every non-optional field, no other (S05);
-- each of its type (S02)
local function check_fields(ty, row, what, at)
  if type(row) ~= "table" then
    fail("S05", at, what .. " is not a table", "{ " .. table.concat(ty.order, ", ") .. " }", describe(row))
  end
  for _, f in ipairs(ty.order) do
    local v = row[f]
    if v == nil and not ty.fields[f].opt then
      fail("S05", at, what .. " has no field " .. q(f), "every field: " .. table.concat(ty.order, ", "), "none",
           "give " .. f .. " a value (" .. tname(ty.fields[f]) .. "), or declare it ui.opt(...)")
    end
    local bad = mismatch(ty.fields[f], v)
    if bad then fail("S02", at, what .. " field " .. q(f) .. " is " .. tname(ty.fields[f]), tname(ty.fields[f]), bad) end
  end
  local raw = getmetatable(row) and getmetatable(row).__raw or row
  for k in pairs(raw) do
    if not ty.fields[k] then
      fail("S05", at, what .. " has a field " .. q(k) .. " nothing declares", "only " .. table.concat(ty.order, ", "),
           q(k), "declare it, or drop it")
    end
  end
end

-- a read-only view of a record or a row, as a handler is handed it
local function frozen(t, what, ty)
  return setmetatable({}, {
    __raw = t,
    __index = function(_, k)
      local v = t[k]
      if v == nil and not (ty and ty.fields[k]) then
        fail("S04", nil, what .. " has no field " .. q(k), "a declared field", q(k))
      end
      return v
    end,
    __newindex = function(_, k, v)
      fail("S03", nil, "a write into " .. what .. "." .. tostring(k), "the whole value replaced",
           "a write into a field", what:match("^row") and "s.MODEL:update(key, { " .. tostring(k) .. " = ... })"
           or "s." .. what .. " = { every field, with " .. tostring(k) .. " = " .. describe(v) .. " }")
    end,
    __pairs = function() return next, t, nil end,
    __len = function() return #t end,
  })
end
local function raw(v) local m = getmetatable(v); return m and m.__raw or v end

-- -- state -------------------------------------------------------------------------

local function undeclared(k, at)
  local names = sorted_keys(DECL)
  local n = near(k, names)
  fail("S01", at, q(k) .. " is not declared in ui.state", "one of " .. table.concat(names, ", "), q(k),
       n and "did you mean " .. q(n) .. "?" or "declare it in ui.state { ... } with its initial value")
end

local function model_of(name) return V[name] end

local function show(x)
  if type(x) == "string" then return "\"" .. x .. "\"" end
  if type(x) == "boolean" then return x and "True" or "False" end
  return x == nil and "(empty)" or tostring(x)
end
-- the text states a secret field edits: the trace shows how long they are, never what they hold
local UNSEEN = {}
local function stars(x) return type(x) == "string" and "\"" .. ("*"):rep(#x) .. "\"" or show(x) end
local function diff(order, a, b)
  local out = {}
  for _, f in ipairs(order) do
    if a[f] ~= b[f] then out[#out + 1] = f .. " " .. show(a[f]) .. " -> " .. show(b[f]) end
  end
  return #out > 0 and table.concat(out, ", ") or nil
end


local function touched(k) GEN = GEN + 1; VER[k] = (VER[k] or 0) + 1 end

local function setv(k, v, why, at)
  local ty = DECL[k]
  if not ty then undeclared(k, at) end
  gate(OP_WRITE, k, at)
  local old = V[k]
  if ty.t == "doc" then
    fail("S03", at, "a write into the document " .. q(k), "its verbs", "s." .. k .. " = ...",
         "s." .. k .. ":go(line, col) moves the caret; :set_text(text) replaces the text")
  end
  if ty.t == "model" then
    fail("S03", at, q(k) .. " is a model, written by its verbs", "s." .. k .. ":set(rows)", "an assignment",
         "s." .. k .. ":set(rows), :put(row), :update(key, fields) or :remove(key)")
  elseif ty.t == "record" then
    if v == nil and not ty.opt then
      fail("S02", at, "the record " .. q(k) .. " cannot be absent", "every field", "nil",
           "declare it ui.opt(ui.record { ... }) to let it be absent")
    end
    if v ~= nil then
      check_fields(ty, v, "the record " .. q(k), at)
      local c = {}
      for f, x in pairs(raw(v)) do c[f] = x end
      v = c
    end
  elseif ty.t == "rowof" then
    local m = model_of(ty.model)
    if type(v) == "table" then v = v[m.key] end
    if v ~= nil and not m.index[v] then
      fail("S02", at, q(k) .. " is a row of " .. q(ty.model) .. " and no row is keyed " .. describe(v),
           "a row, a key of a row, or nil", describe(v))
    end
    if v == nil and not ty.opt then
      fail("S02", at, q(k) .. " is " .. tname(ty) .. " and cannot be nil", tname(ty), "nil",
           "declare it ui.opt(ui.row_of(\"" .. ty.model .. "\"))")
    end
  else
    if v == nil and not ty.opt then
      fail("S02", at, q(k) .. " is " .. tname(ty) .. " and cannot be nil", tname(ty), "nil",
           ty.t == "bool" and "false" or ty.t == "text" and "\"\"" or "declare it ui.opt(...)")
    end
    local bad = mismatch(ty, v)
    if bad then
      local fix = nil
      if ty.t == "int" and type(v) == "number" then fix = "math.tointeger(x) or x // 1"
      elseif ty.t == "int" or ty.t == "number" then fix = "tonumber(x)"
      elseif ty.t == "text" then fix = "tostring(x)"
      elseif ty.t == "enum" then fix = "one of " .. table.concat(ty.values, ", ") end
      fail("S02", at, q(k) .. " is " .. tname(ty), tname(ty), bad, fix)
    end
  end
  local what
  if ty.t == "record" and old ~= nil and v ~= nil then
    what = diff(ty.order, old, v)
    if not what then return end
  elseif ty.t == "record" then
    if old == v then return end
    what = old == nil and "(empty) -> {" .. (diff(ty.order, {}, v) or ""):gsub("%(empty%) %-> ", "") .. "}"
           or "-> (empty)"
  else
    if old == v then return end
    local shown = UNSEEN[k] and stars or show
    what = shown(old) .. " -> " .. shown(v)
  end
  V[k] = v
  touched(k)
  trace("state", k, what .. "   (in " .. (why or in_handler) .. ")")
end

-- -- documents -------------------------------------------------------------------------
--
-- A document state's value is its view: each verb that changes the document a write in the
-- trace (gated as one), its reads free. Lines and columns count from 1.

-- a verb -> the document's method, and the arguments it is given
local DOC_STEPS = { set_text = 1, insert = 1, complete = 1, indent = 1, outdent = 1, cut = 1, paste = 1, duplicate = 1 }
local DOC_CALLS = {
  go = function(d, line, col) return d:go(line - 1, (col or 1) - 1) end,
  place = function(d, line, col, keep) return d:place_at(line, col, keep) end,
  select = function(d, ...) return d:select(...) end,
  find = function(d, query, forward, here, case) return d:seek(query, forward, here, case) end,
  undo = function(d) return d:undo() end, redo = function(d) return d:redo() end,
  copy = function(d) return d:copy() end, select_all = function(d) return d:select_all() end,
}
local DOC_FIELDS = { lines = 1, word = 1, line = 1, col = 1, sel = 1, matches = 1, match = 1, can_undo = 1, can_redo = 1, edits = 1 }
local DOC_VERBS = "set_text, insert, go, place, select, select_all, find, undo, redo, copy, cut, paste, duplicate, indent, outdent, complete"

local function doc_arg(x)
  local r = type(x) == "string" and "'" .. x .. "'" or show(x)
  return #r > 20 and r:sub(1, 20) or r
end

local function doc_view(k)
  local verbs = {}
  local view = setmetatable({}, {
    __index = function(self, key)
      local d = V[k]
      if DOC_FIELDS[key] then return d:field(key) end
      if key == "text" then return d:text() end
      if key == "defs" then return function() return d:defs() end end
      if key == "completions" then return function(_, names, limit) return d:completions(names, limit) end end
      if key == "count" then return function() return d:count() end end
      local call = DOC_CALLS[key] or DOC_STEPS[key] and function(dd, ...) return dd:step(key, ...) end
      if not call then
        fail("S04", where(), "a document has no " .. q(key), "verbs " .. DOC_VERBS .. "; reads text, lines, word, defs, completions, line, col, sel, edits",
             q(key), "call one of its verbs, or read one of its fields")
      end
      local f = verbs[key]
      if f == nil then
        f = function(me, ...)
          local at = where()
          if me ~= self then fail("N01", at, "s." .. k .. "." .. key .. "(...)", "s." .. k .. ":" .. key .. "(...)", "a call with '.'") end
          gate(OP_WRITE, k, at)
          local before = d:summary()
          local got = call(d, ...)
          local after = d:summary()
          if after ~= before then
            local args = table.pack(...)
            local shown = {}
            for i = 1, args.n do shown[i] = doc_arg(args[i]) end
            touched(k)
            trace("state", k, key .. "(" .. table.concat(shown, ", ") .. "): " .. before .. " -> " .. after ..
                  (in_handler and "   (in " .. in_handler .. ")" or ""))
          end
          return got
        end
        verbs[key] = f
      end
      return f
    end,
    __newindex = function(_, key)
      fail("S03", where(), "a write into a document (s." .. k .. "." .. tostring(key) .. " = ...)", "its verbs", "an assignment",
           "s." .. k .. ":go(line, col) moves the caret; :set_text(text) replaces the text")
    end,
  })
  return view
end

local SYS_T = { desk = BOOL, handheld = BOOL, tall = BOOL, wide = BOOL, focus = TEXT }

local function getv(k, at)
  local ty = DECL[k]
  if not ty then undeclared(k, at) end
  if not (building and PAGES[building].reads and PAGES[building].reads[k]) then gate(OP_READ, k, at) end
  if ty.derived then return BACK.derived(k) end
  if ty.t == "doc" then return DOCS[k] end
  local v = V[k]
  if ty.t == "record" then return v and frozen(v, k, ty) or nil end
  if ty.t == "rowof" then
    if v == nil then return nil end
    local m = model_of(ty.model)
    return frozen(m.rows[m.index[v]], "row " .. q(v) .. " of " .. q(ty.model), m.ty)
  end
  return v
end

local S = setmetatable({}, {
  __index = function(_, k) return getv(k) end,
  __newindex = function(_, k, v) setv(k, v) end,
})

local function claim(name, what, at)
  if NAMES[name] then rule("twice", at, name, what, NAMES[name].what, NAMES[name].at) end
  NAMES[name] = { what = what, at = at }
end

-- -- models --------------------------------------------------------------------------

local function index_rows(m)
  m.index = {}
  for i, r in ipairs(m.rows) do m.index[r[m.key]] = i end
end
local function copy_row(m, r, at, what)
  check_fields(m.ty, r, what, at)
  local c = {}
  for f, v in pairs(raw(r)) do c[f] = v end
  return c
end
local function model_write(m, at) gate(OP_WRITE, m.name, at) end
local function model_changed(m, detail)
  touched(m.name)
  trace("state", m.name, detail .. "   (in " .. (in_handler or "?") .. ")")
end

function ModelMT:set(rows)
  local at = where()
  model_write(self, at)
  local out, seen = {}, {}
  for i, r in ipairs(rows) do
    local c = copy_row(self, r, at, "row " .. i .. " of " .. q(self.name))
    local k = c[self.key]
    if seen[k] then fail("S05", at, "two rows of " .. q(self.name) .. " keyed " .. describe(k), "unique keys", describe(k) .. " twice") end
    seen[k] = true
    out[i] = c
  end
  local add, gone, chg, ch = 0, 0, 0, {}
  for _, r in ipairs(out) do
    local i = self.index[r[self.key]]
    if not i then add = add + 1
    else
      local d = diff(self.ty.order, self.rows[i], r)
      if d then chg = chg + 1; ch[#ch + 1] = show(r[self.key]) .. ": " .. d end
    end
  end
  for _, r in ipairs(self.rows) do if not seen[r[self.key]] then gone = gone + 1 end end
  -- moved: kept rows whose place among the kept rows changed
  local was, now_, moved = {}, {}, 0
  for _, r in ipairs(self.rows) do if seen[r[self.key]] then was[#was + 1] = r[self.key] end end
  for _, r in ipairs(out) do if self.index[r[self.key]] then now_[#now_ + 1] = r[self.key] end end
  for i, k in ipairs(now_) do if was[i] ~= k then moved = moved + 1 end end
  if add == 0 and gone == 0 and chg == 0 and moved == 0 and #out == #self.rows then return end
  self.rows = out
  index_rows(self)
  model_changed(self, (add + gone + moved == 0 and chg <= 2 and #ch > 0) and table.concat(ch, "; ")
                or "[" .. #out .. " rows] +" .. add .. " -" .. gone .. " ~" .. chg .. " moved " .. moved)
end
function ModelMT:put(row)
  local at = where()
  model_write(self, at)
  local c = copy_row(self, row, at, "the row put into " .. q(self.name))
  local i = self.index[c[self.key]]
  if i and not diff(self.ty.order, self.rows[i], c) then return end
  if i then self.rows[i] = c else self.rows[#self.rows + 1] = c end
  index_rows(self)
  model_changed(self, "put " .. show(c[self.key]))
end
function ModelMT:update(key, fields)
  local at = where()
  model_write(self, at)
  local i = self.index[key]
  if not i then fail("S05", at, q(self.name) .. " has no row keyed " .. describe(key), "a key of a row", describe(key)) end
  local c = {}
  for f, v in pairs(self.rows[i]) do c[f] = v end
  for f, v in pairs(fields) do
    if f == self.key then fail("S05", at, "an update of " .. q(self.name) .. " changes its key", "other fields", q(f), "remove the row and put a new one") end
    c[f] = v
  end
  c = copy_row(self, c, at, "the row " .. describe(key) .. " of " .. q(self.name) .. " as updated")
  local d = diff(self.ty.order, self.rows[i], c)
  if not d then return end
  self.rows[i] = c
  model_changed(self, show(key) .. ": " .. d)
end
function ModelMT:remove(key)
  local at = where()
  model_write(self, at)
  local i = self.index[key]
  if not i then fail("S05", at, q(self.name) .. " has no row keyed " .. describe(key), "a key of a row", describe(key)) end
  table.remove(self.rows, i)
  index_rows(self)
  model_changed(self, "remove " .. show(key))
end
function ModelMT:find(key)
  local i = self.index[key]
  return i and frozen(self.rows[i], "row " .. q(key) .. " of " .. q(self.name), self.ty) or nil
end
function ModelMT:at(i)
  if math.type(i) ~= "integer" then fail("S02", where(), q(self.name) .. ":at takes an int", "an int", describe(i)) end
  if i < 0 then i = #self.rows + 1 + i end
  local r = self.rows[i]
  return r and frozen(r, "row " .. q(r[self.key]) .. " of " .. q(self.name), self.ty) or nil
end
function ModelMT:count() return #self.rows end
ModelMT.__newindex = function(m, k) fail("S03", where(), "a write into the model " .. q(m.name) .. " by index", "its verbs", "s." .. m.name .. "[" .. tostring(k) .. "] = ...", "s." .. m.name .. ":put(row) or :update(key, fields)") end

function T.state(init)
  local at = where()
  no_build("ui.state", at)
  if type(init) ~= "table" or getmetatable(init) then fail("N01", at, "ui.state takes a table", "ui.state { name = initial, ... }", describe(init)) end
  STATE_AT[#STATE_AT + 1] = at
  for k, v in pairs(init) do
    local ty = typeof(v, "ui.state", at, k)
    claim(k, "state", at)
    DECL[k] = ty
    if ty.opt then V[k] = nil
    elseif ty.t == "enum" then V[k] = ty.init
    elseif ty.t == "record" then
      local z = {}
      for f, fty in pairs(ty.fields) do
        if fty.t == "enum" then z[f] = not fty.opt and fty.init or nil
        elseif not fty.opt then z[f] = zero(fty) end
      end
      V[k] = z
    elseif ty.t == "rowof" then V[k] = nil
    elseif ty.t == "doc" then
      if DOC_NEW == nil then fail("E00", at, "ui.doc needs the UI tree engine, which this build has not", "a build with native/moy_uitree", q(k)) end
      V[k] = DOC_NEW(ty.text, ty.lang)
      DOCS[k] = doc_view(k)
    elseif ty.t == "model" then
      V[k] = setmetatable({ name = k, ty = ty, key = ty.key, rows = {}, index = {} }, ModelMT)
    else V[k] = v end
  end
  return S
end

-- the values label table `name` words, nil where no table has the name
function words_of(name)
  local t = LABELS[name]
  if t == nil then return nil end
  local ks = {}
  for k in pairs(t) do ks[#ks + 1] = k end
  return ks
end

function T.labels(name, t)
  local at = where()
  no_build("ui.labels", at)
  rule("labels", at, name, t)
  if LABELS[name] then rule("twice", at, name, "labels", "labels", "") end
  local c = {}
  for k, v in pairs(t) do c[tostring(k)] = v end
  LABELS[name] = c
end

-- -- derives: a bool condition or a text template over state, written by nobody ---------
--
-- The C engine compiles and computes each one (uit_derive, through the back end); a derive
-- may read one declared below it, and derives that read each other are its G01.
function T.derive(name, o, extra)
  local at = where()
  no_build("ui.derive", at)
  rule("derive", at, name, extra == nil and o or nil)
  local kind, src = o.cond ~= nil and "bool" or "text", o.cond or o.text
  claim(name, "derive", at)
  DECL[name] = { t = kind, derived = src }
  DERIVES[#DERIVES + 1] = { name = name, kind = kind, src = src, at = at }
end

-- -- actions and hooks ---------------------------------------------------------------

-- an action, a hook or a work is live while its unit's case shows: R.live holds the units
-- the engine says the last frame showed (uit_live), nil before a page binds one
local function live(a) return a.unit == nil or R.live == nil or R.live[a.unit] == true end

-- an action's keys, each kept beside the actions that answer it: two on one key are the
-- rules' K02 where one unit holds both, or one is the app's (two units' share it; the engine
-- raises U08 where both show)
local function hold_keys(name, keys, at, unit)
  for _, v in ipairs(keys or {}) do
    for _, other in ipairs(KEYS_ON[v] or {}) do rule("keys", at, v, name, unit, other.name, other.unit) end
    KEYMAP[v] = KEYMAP[v] or name
    KEYS_ON[v] = KEYS_ON[v] or {}
    KEYS_ON[v][#KEYS_ON[v] + 1] = { name = name, unit = unit }
  end
end

function T.action(name, label, fn, o)
  local at = where()
  no_build("ui.action", at)
  o = o or {}
  local rt = type(o) == "table" and type(o.row) == "string" and DECL[o.row] or nil
  rule("action", at, name, label, fn, o.push == nil and arity(fn) or nil, o, rt and (rt.t == "rowof" and "row_of" or rt.t),
       __moy_uitree_checking == true)
  local takes = o.takes or (o.row ~= nil and "row") or "none"
  claim(name, "action", at)
  hold_keys(name, o.keys, at, o.unit)
  ACTION_ORDER[#ACTION_ORDER + 1] = name
  ACTIONS[name] = { name = name, label = label, fn = fn, takes = takes, when = o.when, off = o.off, row = o.row,
                    keys = o.keys, icon = o.icon, hint = o.hint, push = o.push, chars = o.chars, unit = o.unit, at = at }
end

function T.hook(name, fn, o)
  local at = where()
  no_build("ui.hook", at)
  o = o or {}
  rule("hook", at, name, fn, arity(fn), o)
  claim(name, "hook", at)
  ACTION_ORDER[#ACTION_ORDER + 1] = name
  ACTIONS[name] = { name = name, label = "", fn = fn, takes = o.takes or "none", hook = true, unit = o.unit, at = at }
end

-- the built-in `back`: label Back, the back role; pops the page
ACTIONS.back = { name = "back", label = "Back", takes = "none", builtin = true, at = "built-in",
                 fn = function() T.pop() end }
NAMES.back = { what = "built-in action", at = "built-in" }
ACTION_ORDER[1] = "back"

-- a site's reference to an action: it exists, it is no hook where a person
-- sees it, and what the site hands suits its takes
local function use_action(name, hands, at, what, person, code)
  local a = type(name) == "string" and ACTIONS[name] or nil
  local act, lab, names
  if a then
    act = { hook = a.hook == true, takes = a.takes, row = a.row and DECL[a.row].model }
  else
    names = sorted_keys(ACTIONS)
    for k, x in pairs(ACTIONS) do if x.label == name and not x.hook then lab = k end end
  end
  rule("site", at, what, name, act, hands, building and ROWCTX and ROWCTX.name or nil, person == true, lab, names, code or "A02")
  return a
end

-- -- the app declaration and pages -------------------------------------------------------

function T.app(title, o)
  local at = where()
  no_build("ui.app", at)
  o = o or {}
  rule("app", at, title, o, APP and APP.at, true)
  APP = { title = title, o = o, at = at }
end

function T.page(name, build, o)
  local at = where()
  no_build("ui.page", at)
  o = o or {}
  rule("page", at, name, build, o)
  if PAGES[name] then rule("twice", at, name, "page", "page", PAGES[name].at) end
  PAGES[name] = { name = name, fn = build, title = o.title or "", status = o.status, arg = o.arg, shown = o.shown, at = at,
                  world = o.world, back = o.back, rect = o.rect, beside = o.beside, bar = o.bar, reads = o.reads, stay = o.stay }
  PAGE_ORDER[#PAGE_ORDER + 1] = name
end

-- every declaration is in: derives compile, pages' titles and arguments check
local function seal()
  if sealed then return end
  sealed = true
  for _, name in ipairs(PAGE_ORDER) do
    local p = PAGES[name]
    if p.arg ~= nil then
      local ty = DECL[p.arg]
      if type(p.arg) ~= "string" or not ty or ty.t ~= "rowof" then
        fail("P04", p.at, "the page " .. q(name) .. "'s arg " .. describe(p.arg) .. " names no row_of", "a ui.row_of state the push writes",
             ty and tname(ty) or "undeclared")
      end
    end
    if p.shown ~= nil then use_action(p.shown, "none", p.at, "the page " .. q(name) .. "'s shown") end
    if p.reads ~= nil then
      local of = {}
      for _, k in ipairs(type(p.reads) == "table" and p.reads or { p.reads }) do
        if not DECL[k] then undeclared(k, p.at) end
        if DECL[k].derived then
          fail("T03", p.at, "the page " .. q(name) .. "'s reads names " .. q(k) .. ", a derive", "states", q(k), "the states it is worked out from")
        end
        of[#of + 1], of[k] = k, true
      end
      p.reads = of
    end
    for i, side in ipairs({ "left", "right" }) do
      local other = p.beside and p.beside[i]
      if other and other ~= "" and not PAGES[other] then
        fail("P01", p.at, "the page " .. q(name) .. "'s beside names " .. describe(other) .. " to its " .. side,
             "a page of the app, or \"\"", describe(other), "beside = { \"LEFT PAGE\", \"RIGHT PAGE\" }")
      end
    end
  end
  for name, a in pairs(ACTIONS) do
    if a.push then rule("push", a.at, name, a.push, PAGE_ORDER) end
  end
end

-- -- nodes -----------------------------------------------------------------------------

local NodeMT = {}
-- the contract's table (native/moy_uitree's schema) checks every prop's name, class and words:
-- __moy_uitree_check(kind, prop, class, text) answers its type, or nil and the code and message
local CHECK = __moy_uitree_check
__moy_uitree_check = nil
if CHECK == nil then
  fail("E00", "load", "the UI tree's checks are not in this build", "a build with native/moy_uitree", "none")
end
-- what the table has that this layer does not build yet
local OWN = {}
-- a parent's prop the table lets every child carry: the one kind the layer builds it on, beside
-- the kinds whose own prop it is
local CHILD = { span = "button", grow = "field" }
local CHILD_OWN = { ["pane.grow"] = true, ["panes.grow"] = true }
-- whose the page is: moy_uitree_check.h's UIT_VC_APP, or a game's UIT_VC_GAME (uitree_game.lua);
-- a game's `clock` is its ticks', which its timers run on
local OWNER, GAME_CLOCK = 16, nil
local STOPS = { button = 1, link = 1, toggle = 1, slider = 1, field = 1, bubble = 1, rows = 1 }

-- a value's class, as the table's check names them (moy_uitree_check.h's UIT_VC_*)
local function vclass(v)
  local t = type(v)
  if t == "string" then return 1 end
  if t == "number" then return math.type(v) == "integer" and 2 or 7 end
  if t == "boolean" then return 3 end
  if t == "function" then return 6 end
  if t == "table" then return (v[1] ~= nil or next(v) == nil) and 4 or 5 end
  return 0
end

-- a kind the table marks a game's own (N09)
local function game_only(kind, at)
  local _, code, what, expected, fix = CHECK(kind, "", OWNER, nil)
  if code then fail(code, at, what, expected, nil, fix ~= "" and fix or nil) end
end

local function check_opts(kind, o, at)
  if o == nil then return {} end
  if type(o) ~= "table" or getmetatable(o) ~= nil then
    fail("N01", at, "ui." .. kind .. "'s props are " .. describe(o), "a table of NAME = VALUE", describe(o))
  end
  if o[1] ~= nil then
    fail("N01", at, "ui." .. kind .. " is given a positional prop " .. describe(o[1]), "the head positional, every other prop named",
         describe(o[1]), "name it: { value = ... }")
  end
  for k, v in pairs(o) do
    if OWN[kind .. "." .. k] == false or (CHILD[k] and CHILD[k] ~= kind and not CHILD_OWN[kind .. "." .. k]) then
      fail("E00", at, "the Lua layer does not build ui." .. kind .. "'s " .. k .. " yet",
           CHILD[k] and "it on ui." .. CHILD[k] .. " alone" or "a prop this layer builds", q(k), "drop it")
    end
    local ty, code, what, expected, fix = CHECK(kind, k, vclass(v) | OWNER, type(v) == "string" and v or nil)
    if code then
      fail(code, at, what, expected ~= "" and expected or fix, ty and describe(v) or q(k), fix ~= "" and fix or nil)
    end
    -- the table took the value; the engine compiles its templates and conditions as the page
    -- lowers, each mistake at the call's line
    if ty == "conds" then
      for _, c in pairs(v) do
        if type(c) ~= "string" then fail("N01", at, "ui." .. kind .. "'s " .. k .. " holds " .. describe(c), "a condition (a text)", describe(c)) end
      end
    elseif ty == "list" or ty == "list:tpl" then
      if ty == "list" and #v == 0 then fail("N01", at, "ui." .. kind .. "'s " .. k .. " is an empty table", "a list: { ... }", "{}") end
      for _, x in ipairs(v) do
        local ints = k == "sizes" or k == "min" or k == "rect"
        if not (type(x) == "string" and k ~= "min" and k ~= "rect" or (ints and math.type(x) == "integer")) then
          fail("N01", at, "ui." .. kind .. "'s " .. k .. " holds " .. describe(x),
               k == "sizes" and "ints or weights (\"2*\")" or k == "min" and "two ints, { w, h }" or k == "rect" and "four ints, { x, y, w, h }" or "texts", describe(x))
        end
      end
    elseif ty == "int" and kind == "grid" and type(v) == "number" and v < 1 then
      fail("N01", at, "ui.grid's " .. k .. " is " .. describe(v), "an int, at least 1", describe(v))
    end
  end
  return o
end

local function node(kind, at)
  if not parent then
    fail("B03", at, "ui." .. kind .. " outside a page's build", "nodes made inside a function given to ui.page",
         in_handler and "a handler (" .. in_handler .. ")" or "the module's top level",
         "ui.page(\"NAME\", function() ui." .. kind .. "(...) end)")
  end
  local n = setmetatable({ kind = kind, a = {}, o = {}, kids = {}, at = at, row = ROWCTX }, NodeMT)
  parent.kids[#parent.kids + 1] = n
  n.up = parent
  return n
end

local function run_body(n, body)
  if type(body) ~= "function" then
    fail("N01", n.at, "ui." .. n.kind .. "'s body is " .. describe(body), "a function, the last argument", describe(body))
  end
  n.kids = {}
  local sp = parent
  parent = n
  local ok, r = pcall(body)
  parent = sp
  if not ok then error(r, 0) end
  T.stats.builds = T.stats.builds + 1
end

-- a node's head: a text that is a template
local function head_text(kind, v, at, what)
  if type(v) ~= "string" then
    fail("N01", at, "ui." .. kind .. "'s " .. what .. " is " .. describe(v), "a text (a template)", describe(v),
         type(v) == "table" and "ui." .. kind .. "(TEXT, { props }" .. ") : the head comes first" or nil)
  end
  return v
end

-- (head?, props?, body?) after the head
local function tail(kind, args, from, at)
  local o, body
  for i = from, args.n do
    local v = args[i]
    if type(v) == "function" then
      if i ~= args.n then fail("N01", at, "ui." .. kind .. "'s body is not its last argument", "the body last", "more after it") end
      body = v
    elseif v ~= nil then
      if o then fail("N01", at, "ui." .. kind .. " has an extra argument " .. describe(v), "(head, { props }, body)", describe(v)) end
      o = v
    end
  end
  return o, body
end

local function container(kind, has_head, needs_body)
  return function(...)
    local at = where()
    local args = table.pack(...)
    local n = node(kind, at)
    local from = 1
    if has_head then n.a[1] = head_text(kind, args[1], at, "caption"); from = 2 end
    local o, body = tail(kind, args, from, at)
    n.o = check_opts(kind, o, at)
    if n.o.close ~= nil then use_action(n.o.close, "none", at, "ui." .. kind .. "'s close", false) end
    if needs_body or body then run_body(n, body) end
    return n
  end
end
T.group = container("group", true, true)
T.foot = container("foot", false, true)

function T.row(...)
  local at = where()
  local args = table.pack(...)
  local n = node("row", at)
  local from = 1
  if type(args[1]) == "string" then n.o_key = args[1]; from = 2 end
  local o, body = tail("row", args, from, at)
  n.o = check_opts("row", o, at)
  if n.o_key then n.o.key = n.o_key end
  if n.o.close ~= nil then use_action(n.o.close, "none", at, "ui.row's close", false) end
  run_body(n, body)
  local grow = 0
  for _, k in ipairs(n.kids) do if k.o.grow then grow = grow + 1 end end
  if grow > 1 then fail("N01", at, "ui.row has " .. grow .. " children with grow", "one child that grows", tostring(grow)) end
  return n
end

function T.scroll(key, ...)
  local at = where()
  local n = node("scroll", at)
  if type(key) ~= "string" or not key:match("^[%a_][%w_]*$") then
    fail("N01", at, "ui.scroll's key is " .. describe(key), "a word: ui.scroll(\"list\", function() ... end)", describe(key))
  end
  local o, body = tail("scroll", table.pack(...), 1, at)
  n.o = check_opts("scroll", o, at)
  n.o.key = key
  run_body(n, body)
  return n
end

function T.rule(o)
  local at = where()
  local n = node("rule", at)
  n.o = check_opts("rule", o, at)
  return n
end

-- a month's calendar: year=, month= (1-12) and today= ints; its head's chevrons fire prev= and next=
function T.month(o)
  local at = where()
  local n = node("month", at)
  n.o = check_opts("month", o, at)
  if n.o.prev then use_action(n.o.prev, "none", at, "ui.month's prev", true) end
  if n.o.next then use_action(n.o.next, "none", at, "ui.month's next", true) end
  return n
end

-- a picture at its own place: image state NAME's picture, its icon on a tinted tile while it has
-- none (with no NAME the icon's tile alone); look="tile" a carousel's tile of its own, its shadow
-- round it; on= the action a tap on it or Enter fires, which makes it a stop
function T.picture(name, o, extra)
  local at = where()
  local n = node("picture", at)
  if type(name) == "table" and o == nil then name, o = nil, name end
  if (name ~= nil and type(name) ~= "string") or type(o) ~= "table" or extra ~= nil then
    fail("N01", at, "ui.picture takes an image state's name, then its props", "ui.picture(\"cover\", { icon = \"games\", side = 64 })",
         describe(name))
  end
  n.o = check_opts("picture", o, at)
  if name ~= nil then n.o.image = name end
  if n.o.on then use_action(n.o.on, "none", at, "ui.picture's on", true) end
  return n
end

local function leaf(kind)
  return function(text, o, extra)
    local at = where()
    local n = node(kind, at)
    if extra ~= nil then fail("N01", at, "ui." .. kind .. " has an extra argument " .. describe(extra), "(TEXT, { props })", describe(extra)) end
    n.a[1] = head_text(kind, text, at, kind == "info" and "label" or "text")
    n.o = check_opts(kind, o, at)
    return n
  end
end
T.label = leaf("label")
T.info = leaf("info")
T.status = leaf("status")

function T.note(o, extra)
  local at = where()
  local n = node("note", at)
  if type(o) ~= "table" or extra ~= nil then
    fail("N01", at, "ui.note takes its props alone", "ui.note({ icon = \"warn\", lines = { ... } })", describe(o))
  end
  n.o = check_opts("note", o, at)
  if type(n.o.lines) ~= "table" then fail("N01", at, "ui.note has no lines", "lines = { \"...\" }", "none") end
  return n
end

function T.empty(title, o, body)
  local at = where()
  local n = node("empty", at)
  if type(o) == "function" then o, body = nil, o end
  n.a[1] = head_text("empty", title, at, "title")
  n.o = check_opts("empty", o, at)
  if body then run_body(n, body) end
  return n
end

-- a toast: its text and icon in a pill over the page's body, above its foot
function T.toast(text, o)
  local at = where()
  local n = node("toast", at)
  n.a[1] = head_text("toast", text, at, "text")
  n.o = check_opts("toast", o, at)
  return n
end

-- a value between two chevrons: the back one fires prev=, the forward one next=, each greyed
-- while its action is off; tone= "dim", grow= a fill along a row
function T.stepper(value, o)
  local at = where()
  local n = node("stepper", at)
  n.a[1] = head_text("stepper", value, at, "value")
  n.o = check_opts("stepper", o, at)
  if n.o.prev then use_action(n.o.prev, "none", at, "ui.stepper's prev", true) end
  if n.o.next then use_action(n.o.next, "none", at, "ui.stepper's next", true) end
  return n
end

local function row_hands() return ROWCTX and "row" or "none" end

function T.bubble(text, o)
  local at = where()
  local n = node("bubble", at)
  n.a[1] = head_text("bubble", text, at, "text")
  n.o = check_opts("bubble", o, at)
  if n.o.on then use_action(n.o.on, row_hands(), at, "ui.bubble's on", true) end
  if n.o.cut then use_action(n.o.cut, row_hands(), at, "ui.bubble's cut", true) end
  return n
end

-- a button and a link name their action; the label, icon and hint are the
-- action's unless the site gives its own
local function actioned(kind)
  return function(name, o, extra)
    local at = where()
    local n = node(kind, at)
    if extra ~= nil or (o ~= nil and type(o) ~= "table") then
      fail("N01", at, "ui." .. kind .. "(" .. q(name) .. ") has a positional " .. describe(extra or o), "ui." .. kind .. "(ACTION, { props })",
           describe(extra or o), kind == "link" and "{ value = ... }" or "{ kind = ... }")
    end
    n.o = check_opts(kind, o, at)
    local hands = n.o.arg ~= nil and "arg" or row_hands()
    local a = use_action(name, hands, at, "ui." .. kind .. "(" .. q(name) .. ")", true)
    n.action = name
    n.a[1] = n.o.label or a.label
    if n.o.arg ~= nil and type(n.o.arg) ~= "string" and math.type(n.o.arg) ~= "integer" then
      fail("N01", at, "ui." .. kind .. "'s arg is " .. describe(n.o.arg), "a literal text or int", describe(n.o.arg))
    end
    return n
  end
end
T.button = actioned("button")
T.link = actioned("link")

-- a two-way control names its state; its on= names an action or hook that
-- takes nothing (the value is in state)
local function two_way(kind, name, want, o, at)
  local n = node(kind, at)
  if type(name) ~= "string" then
    fail("N01", at, "ui." .. kind .. "'s head is " .. describe(name), "the state it edits, by name", describe(name),
         type(o) == "string" and "ui." .. kind .. "(\"" .. o .. "\", { label = \"" .. name .. "\" })" or nil)
  end
  local ty = DECL[name]
  if not ty then undeclared(name, at) end
  if ty.derived then fail("S09", at, "ui." .. kind .. " edits the derive " .. q(name), "a state", "a derive") end
  local ok = false
  for _, t in ipairs(want) do if ty.t == t and not ty.opt then ok = true end end
  if not ok then fail("T03", at, "ui." .. kind .. " edits " .. q(name) .. ", which is " .. tname(ty), table.concat(want, " or "), tname(ty)) end
  n.a[2] = name
  n.o = check_opts(kind, o, at)
  n.a[1] = n.o.label or ""
  rule("off", at, kind, name, n.o.when, n.o.off)
  for _, p in ipairs({ "on", "changed" }) do
    local h = n.o[p]
    if h ~= nil then
      use_action(h, "none", at, "ui." .. kind .. "'s " .. p, false, "W01")
    end
  end
  return n
end
function T.toggle(name, o) return two_way("toggle", name, { "bool" }, o, where()) end
function T.slider(name, o)
  local at = where()
  local n = two_way("slider", name, { "int", "number" }, o, at)
  if n.o.lo == nil or n.o.hi == nil then fail("N01", at, "ui.slider(" .. q(name) .. ") has no range", "lo = and hi =", "none") end
  return n
end
function T.field(name, o)
  if type(o) == "table" and o.secret then UNSEEN[name] = true end
  return two_way("field", name, { "text" }, o, where())
end
-- a palette's colours as square cells, bound to the int of the current one
function T.cells(name, o) return two_way("cells", name, { "int" }, o, where()) end

local function model_arg(kind, name, at)
  local ty = type(name) == "string" and DECL[name]
  if not ty then undeclared(tostring(name), at) end
  if ty.t ~= "model" then fail("T03", at, "ui." .. kind .. " lists " .. q(name) .. ", which is " .. tname(ty), "a model", tname(ty)) end
  ty.name = name
  return ty
end

function T.rows(name, o, body)
  local at = where()
  if body == nil and type(o) == "function" then o, body = nil, o end
  local n = node("rows", at)
  local m = model_arg("rows", name, at)
  n.a[1] = name
  n.o = check_opts("rows", o, at)
  if n.o.check and n.o.current == nil then fail("N01", at, "ui.rows has check and no current", "check with current", "check alone") end
  if n.o.changed ~= nil then use_action(n.o.changed, "row", at, "ui.rows' changed", false) end
  local ctx = { fields = m.fields, order = m.order, name = name }
  n.ctx = ctx
  local sr = ROWCTX
  if n.o.by == nil then
    if type(body) ~= "function" then
      fail("N01", at, "ui.rows(" .. q(name) .. ") has no body", "ui.rows(MODEL, { props }, function() ... end)", describe(body),
           type(body) == "table" and "a table of cases needs by = \"FIELD\"" or nil)
    end
    local c = setmetatable({ kind = "case", a = {}, o = {}, kids = {}, at = at }, NodeMT)
    ROWCTX = ctx
    local ok, err = pcall(run_body, c, body)
    ROWCTX = sr
    if not ok then error(err, 0) end
    n.body = c
  else
    local by = n.o.by
    local fty = m.fields[by]
    if not fty or fty.t ~= "enum" or fty.opt then
      fail("T03", at, "ui.rows(" .. q(name) .. ") picks kinds by " .. describe(by), "an enum field of the rows",
           fty and tname(fty) or "no such field")
    end
    if type(body) ~= "table" then
      fail("N01", at, "ui.rows(" .. q(name) .. ", { by = " .. q(by) .. " }) has no cases", "a table of functions, one per value",
           describe(body))
    end
    local given, bodies = {}, {}
    for k, f in pairs(body) do given[#given + 1] = tostring(k); bodies[#bodies + 1] = f end
    rule("cases", at, "ui.rows", name, fty.values, given, bodies)
    n.cases = {}
    local made = {}
    for _, v in ipairs(fty.values) do
      local f = body[v] or body["_"]
      if made[f] then n.cases[v] = made[f]
      else
        local c = setmetatable({ kind = "case", a = { v }, o = {}, kids = {}, at = at }, NodeMT)
        ROWCTX = ctx
        local ok, err = pcall(run_body, c, f)
        ROWCTX = sr
        if not ok then error(err, 0) end
        made[f], n.cases[v] = c, c
      end
    end
  end
  return n
end

-- the type of a state, or of a record's or a row_of's field (NAME.FIELD), that a switch names
local function state_type(name, at)
  local head, rest = name:match("^([^.]+)%.(.+)$")
  local ty = DECL[head or name]
  if not ty then
    local n = near(head or name, sorted_keys(DECL))
    fail("T02", at, "ui.switch names " .. q(head or name) .. ", which nothing declares", "a declared name", q(head or name),
         n and "did you mean " .. q(n) .. "?" or "declare it in ui.state { ... }")
  end
  if not head then return ty end
  local decl = ty.t == "record" and ty or ty.t == "rowof" and DECL[ty.model] or nil
  local fty = decl and decl.fields[rest]
  if not fty then
    fail("T03", at, "ui.switch reads " .. q(name) .. ", and " .. q(head) .. " has no field " .. q(rest), "a record's or a row_of's field", tname(ty))
  end
  return fty
end

function T.switch(name, cases, extra)
  local at = where()
  local n = node("switch", at)
  if type(name) ~= "string" then fail("N01", at, "ui.switch's head is " .. describe(name), "a state's name", describe(name)) end
  if extra ~= nil then fail("N01", at, "ui.switch has an extra argument", "ui.switch(NAME, { value = function() ... end })", describe(extra)) end
  local ty = state_type(name, at)
  local values
  if ty.t == "enum" then values = ty.values
  elseif ty.t == "bool" then values = { "true", "false" }
  else
    fail("T03", at, "ui.switch(" .. q(name) .. ") switches on " .. tname(ty), "an enum or a bool", tname(ty),
         "shown = \"NAME=value\" on each part")
  end
  if ty.opt then fail("T03", at, "ui.switch(" .. q(name) .. ") switches on an optional", "an enum or a bool that is never absent", tname(ty)) end
  if type(cases) ~= "table" then fail("N01", at, "ui.switch's cases are " .. describe(cases), "{ value = function() ... end }", describe(cases)) end
  local given, bodies = {}, {}
  for k, f in pairs(cases) do given[#given + 1] = tostring(k); bodies[#bodies + 1] = f end
  rule("cases", at, "ui.switch", name, values, given, bodies)
  n.a[1], n.o = name, { key = "switch:" .. name }
  n.built = {}
  for _, v in ipairs(values) do
    local f = cases[v] or (v == "true" and cases[true]) or (v == "false" and cases[false]) or cases["_"]
    local c = setmetatable({ kind = "case", a = { v }, o = { key = v }, kids = {}, at = at }, NodeMT)
    if type(f) == "table" then f, c.unit = f[1], f.unit end
    run_body(c, f)
    n.built[v] = c
  end
  return n
end

function T.popover(key, o, body)
  local at = where()
  local n = node("popover", at)
  if type(key) ~= "string" then fail("N01", at, "ui.popover's key is " .. describe(key), "a text", describe(key)) end
  n.a[1] = key
  n.o = check_opts("popover", o, at)
  n.o.key = key
  if n.o.close ~= nil then use_action(n.o.close, "none", at, "ui.popover's close", false) end
  run_body(n, body)
  return n
end

function T.dialog(title, o, body)
  local at = where()
  local n = node("dialog", at)
  n.a[1] = head_text("dialog", title, at, "title")
  n.o = check_opts("dialog", o, at)
  local buttons = n.o.buttons
  if type(buttons) ~= "table" or #buttons == 0 then
    fail("N01", at, "ui.dialog's buttons are " .. describe(buttons), "buttons = { \"cancel\", \"switch\" }: actions", describe(buttons))
  end
  for _, b in ipairs(buttons) do use_action(b, "none", at, "ui.dialog's button " .. q(b), true) end
  if n.o.labels ~= nil and #n.o.labels ~= #buttons then
    fail("N01", at, "ui.dialog has " .. #n.o.labels .. " labels for its " .. #buttons .. " buttons",
         "one label a button, in the buttons' order, or no labels (each its action's label)", describe(n.o.labels))
  end
  run_body(n, body)
  return n
end

-- -- the C engine's kinds ------------------------------------------------------------

-- a state named by a node's head, of one of the types `want` names
local function head_state(kind, name, want, at)
  if type(name) ~= "string" then fail("N01", at, "ui." .. kind .. "'s head is " .. describe(name), "a state's name", describe(name)) end
  local ty = DECL[name]
  if not ty then undeclared(name, at) end
  for _, t in ipairs(want) do if ty.t == t and not ty.opt then return ty end end
  fail("T03", at, "ui." .. kind .. " shows " .. q(name) .. ", which is " .. tname(ty), table.concat(want, " or "), tname(ty))
end

-- a bar of how much of max= is done: its head an int state, or a template of an int
function T.progress(value, o)
  local at = where()
  local n = node("progress", at)
  if type(value) == "string" and not value:find("{", 1, true) then head_state("progress", value, { "int" }, at); value = "{" .. value .. "}" end
  n.a[1] = head_text("progress", value, at, "value")
  n.o = check_opts("progress", o, at)
  if n.o.max == nil then fail("N01", at, "ui.progress(" .. q(value) .. ") has no max", "max = \"{NAME}\" (an int), or 0 for work of no known size", "none") end
  return n
end

-- one of several values: an enum's, each worded by a label table, or a row_of's rows, each worded by text=
function T.seg(name, o)
  local at = where()
  local n = node("seg", at)
  local ty = head_state("seg", name, { "enum", "rowof" }, at)
  n.a[2] = name
  if ty.t == "rowof" then
    local m = DECL[ty.model]
    local ctx = { fields = m.fields, order = m.order, name = ty.model }
    local sr = ROWCTX
    ROWCTX = ctx
    local ok, err = pcall(check_opts, "seg", o, at)
    ROWCTX = sr
    if not ok then error(err, 0) end
    n.o = err
    if n.o.text == nil or n.o.labels ~= nil then
      fail("N01", at, "ui.seg(" .. q(name) .. ") over a row_of words each row with text", "text = \"{.FIELD}\"", n.o.labels and "labels" or "none")
    end
  else
    n.o = check_opts("seg", o, at)
    if n.o.text ~= nil then fail("N01", at, "ui.seg(" .. q(name) .. "): text words a row_of's rows", "labels = \"TABLE\" for an enum", "text") end
    rule("cover", at, "ui.seg", name, n.o.labels, words_of(n.o.labels), ty.values)
  end
  n.a[1] = n.o.label or ""
  if n.o.on ~= nil then use_action(n.o.on, "none", at, "ui.seg's on", false) end
  return n
end

-- a text state's lines, or a model's rows' first text field, read only
function T.text_view(name, o)
  local at = where()
  local n = node("text_view", at)
  local ty = head_state("text_view", name, { "text", "model" }, at)
  n.a[2] = name
  n.o = check_opts("text_view", o, at)
  if n.o.face == "ui" and n.o.syntax ~= nil then fail("N01", at, "ui.text_view with face = \"ui\" and syntax", "prose takes no syntax", "syntax") end
  if ty.t == "model" then
    for _, f in ipairs(ty.order) do
      if f ~= ty.key and ty.fields[f].t == "text" and not ty.fields[f].opt then n.field = f; break end
    end
    if not n.field then fail("T03", at, "ui.text_view(" .. q(name) .. "): its model has no text field", "a text field beside the key", "none") end
  end
  return n
end

-- the console's text editor over a document state (ui.doc): typed keys go into it with no app
-- code; find= names the query's text state, marks= a model of (line, kind, words) it marks
function T.text_editor(name, o)
  local at = where()
  local n = node("text_editor", at)
  head_state("text_editor", name, { "doc" }, at)
  n.a[2] = name
  n.o = check_opts("text_editor", o, at)
  return n
end

function T.menu(caption, body)
  local at = where()
  local n = node("menu", at)
  if type(caption) == "function" then caption, body = "", caption end
  n.a[1] = head_text("menu", caption or "", at, "caption")
  n.o = {}
  run_body(n, body)
  return n
end

-- an item of a menu: its action's label and icon unless it gives its own
function T.item(name, o)
  local at = where()
  local n = node("item", at)
  n.o = check_opts("item", o, at)
  use_action(name, row_hands(), at, "ui.item(" .. q(name) .. ")", true)
  n.action = name
  return n
end

-- rows as a table: a header of cols, one ui.col a column, each a template over the row
function T.table(name, o, body)
  local at = where()
  if body == nil and type(o) == "function" then o, body = nil, o end
  local n = node("table", at)
  local m = model_arg("table", name, at)
  n.a[1] = name
  n.o = check_opts("table", o, at)
  if n.o.cur ~= nil then
    local ty = DECL[n.o.cur]
    if not ty or ty.t ~= "rowof" or ty.model ~= name then
      fail("T03", at, "ui.table's cur " .. describe(n.o.cur), "a ui.row_of(\"" .. name .. "\") state", ty and tname(ty) or "undeclared")
    end
  end
  for _, p in ipairs({ "on", "changed" }) do
    if n.o[p] ~= nil then use_action(n.o[p], "row", at, "ui.table's " .. p, false) end
  end
  local c = setmetatable({ kind = "case", a = {}, o = {}, kids = {}, at = at }, NodeMT)
  local sr = ROWCTX
  ROWCTX = { fields = m.fields, order = m.order, name = name }
  local ok, err = pcall(run_body, c, body)
  ROWCTX = sr
  if not ok then error(err, 0) end
  if n.o.cols and #n.o.cols ~= #c.kids then
    fail("N01", at, "ui.table(" .. q(name) .. ") has " .. #n.o.cols .. " headers and " .. #c.kids .. " columns", "one header a column", tostring(#c.kids))
  end
  n.body = c
  return n
end
function T.col(text, extra)
  local at = where()
  local n = node("col", at)
  if extra ~= nil then fail("N01", at, "ui.col takes its text alone", "ui.col(\"{.FIELD}\")", describe(extra)) end
  n.a[1] = head_text("col", text, at, "text")
  n.o = {}
  return n
end

-- a tab strip bound two-way to an enum: a tab a value, worded by the label table
-- labels= (and drawn with icons=), offered= a condition per value it shows
function T.tabs(name, o, extra)
  local at = where()
  local n = node("tabs", at)
  if extra ~= nil then fail("N01", at, "ui.tabs takes its state and its props", "ui.tabs(NAME, { labels = \"TABLE\" })", describe(extra)) end
  local ty = head_state("tabs", name, { "enum", "rowof" }, at)
  n.a[2] = name
  if ty.t == "rowof" then
    local m = DECL[ty.model]
    local ctx = { fields = m.fields, order = m.order, name = ty.model }
    local sr = ROWCTX
    ROWCTX = ctx
    local ok, err = pcall(check_opts, "tabs", o, at)
    ROWCTX = sr
    if not ok then error(err, 0) end
    n.o = err
    if n.o.text == nil or n.o.labels ~= nil or n.o.icons ~= nil or n.o.offered ~= nil then
      fail("N01", at, "ui.tabs(" .. q(name) .. ") over a row_of words each row with text", "text = \"{.FIELD}\"", n.o.labels and "labels" or "none")
    end
    if n.o.on ~= nil then use_action(n.o.on, "none", at, "ui.tabs' on", false) end
    return n
  end
  n.o = check_opts("tabs", o, at)
  if n.o.text ~= nil then fail("N01", at, "ui.tabs(" .. q(name) .. "): text words a row_of's rows", "labels = \"TABLE\" for an enum", "text") end
  rule("cover", at, "ui.tabs", name, n.o.labels, words_of(n.o.labels), ty.values)
  if n.o.icons ~= nil then rule("cover", at, "ui.tabs", name, n.o.icons, words_of(n.o.icons), {}) end
  for v in pairs(n.o.offered or {}) do
    if not ty.set[v] then
      fail("N01", at, "ui.tabs(" .. q(name) .. ")'s offered names " .. describe(v) .. ", not a value", "one of " .. table.concat(ty.values, ", "), describe(v))
    end
  end
  if n.o.on ~= nil then use_action(n.o.on, "none", at, "ui.tabs' on", false) end
  return n
end

-- rows as cards: one ui.card a row, a stop that fires its action with the row
function T.cards(name, o, body)
  local at = where()
  if body == nil and type(o) == "function" then o, body = nil, o end
  local n = node("cards", at)
  local m = model_arg("cards", name, at)
  n.a[1] = name
  n.o = check_opts("cards", o, at)
  if n.o.new ~= nil then use_action(n.o.new, "none", at, "ui.cards' new", true) end
  if n.o.changed ~= nil then use_action(n.o.changed, "row", at, "ui.cards' changed", false) end
  local ctx = { fields = m.fields, order = m.order, name = name }
  n.ctx = ctx
  local c = setmetatable({ kind = "case", a = {}, o = {}, kids = {}, at = at }, NodeMT)
  local sr = ROWCTX
  ROWCTX = ctx
  local ok, err = pcall(run_body, c, body)
  ROWCTX = sr
  if not ok then error(err, 0) end
  n.body = c
  return n
end
-- keycap hints along a row, one a row of the model: keys= its keys and label= what they do,
-- templates of the row; the rows tail= holds at the row's end, the rows drop= holds the first to go
-- where the rest run into them; no stop, a press fires on= with its row
function T.hints(name, o)
  local at = where()
  local n = node("hints", at)
  local m = model_arg("hints", name, at)
  n.a[1] = name
  local sr = ROWCTX
  ROWCTX = { fields = m.fields, order = m.order, name = name }
  local ok, err = pcall(check_opts, "hints", o, at)
  ROWCTX = sr
  if not ok then error(err, 0) end
  n.o = err
  if n.o.on ~= nil then use_action(n.o.on, "row", at, "ui.hints' on", true) end
  return n
end

-- a game's item grid: a cell a row of the model in order, its int fields `tile` (on the game's
-- sheet, -1 an empty cell) and `count`, cols= to a row and rows= of them. One stop: the arrows walk
-- the cells, A lifts the item in one and drops it in another of the page, B puts it back; a finger
-- drags. A drop runs move= (an action that takes "cells") with the two cells, from and to, each
-- { the model's name, the row's index }: the model is the game's to write
function T.items(name, o)
  local at = where()
  game_only("items", at)
  local n = node("items", at)
  model_arg("items", name, at)
  n.a[1] = name
  n.o = check_opts("items", o, at)
  if n.o.move ~= nil then use_action(n.o.move, "cells", at, "ui.items' move", true) end
  return n
end

-- a game's look for its pages, once: the 9-slices they draw from on the game's own sheet, each
-- named by the top-left tile of a 3x3 block (panel, button, focus, item: an item cell's), the inks of
-- their text (ink, dim, focus_ink) and the ground a world = "run" page is cleared to, palette
-- indices, and the sheet's transparent index (key)
local SKIN = {}
function T.skin(o)
  local at = where()
  no_build("ui.skin", at)
  if not GAME_CLOCK then fail("N09", at, "ui.skin is a game's, not an app's", nil, nil, "drop it") end
  local want = { panel = -1, button = -1, focus = -1, item = -1, ink = -1, dim = -1, focus_ink = -1, ground = 0, key = 0 }
  for k, v in pairs(o or {}) do
    if want[k] == nil then
      fail("N01", at, "ui.skin has no " .. describe(k), "one of " .. table.concat(sorted_keys(want), ", "), describe(k))
    end
    if math.type(v) ~= "integer" then fail("N01", at, "ui.skin's " .. k .. " is " .. describe(v), "an int", describe(v)) end
  end
  for k, v in pairs(want) do SKIN[k] = o and o[k] or v end
end

function T.card(name, o)
  local at = where()
  local n = node("card", at)
  n.o = check_opts("card", o, at)
  use_action(name, row_hands(), at, "ui.card(" .. q(name) .. ")", true)
  n.action = name
  return n
end

-- the room parted along dir= by sizes=, a child a part; a grid of cols x rows cells, a child a cell (or span of them)
function T.split(o, body)
  local at = where()
  local n = node("split", at)
  n.o = check_opts("split", o, at)
  if n.o.dir == nil or n.o.sizes == nil then fail("N01", at, "ui.split takes dir and sizes", "ui.split({ dir = \"row\", sizes = { 1, 2 } }, body)", "none") end
  run_body(n, body)
  return n
end
function T.grid(o, body)
  local at = where()
  local n = node("grid", at)
  n.o = check_opts("grid", o, at)
  if n.o.cols == nil or n.o.rows == nil then fail("N01", at, "ui.grid takes cols and rows", "ui.grid({ cols = 2, rows = 3 }, body)", "none") end
  run_body(n, body)
  return n
end
function T.panel(key, body)
  local at = where()
  local n = node("panel", at)
  if type(key) ~= "string" or not key:match("^[%a_][%w_]*$") then
    fail("N01", at, "ui.panel's key is " .. describe(key), "a word: ui.panel(\"side\", function() ... end)", describe(key))
  end
  n.o = { key = key }
  run_body(n, body)
  return n
end

-- -- the panes: a page that holds them is placed ------------------------------------------

-- a state named by a pane's prop, of type `t`, optional where `opt`
local function pane_state(kind, prop, name, t, opt, at, fix)
  local ty = DECL[name]
  if not ty then undeclared(name, at) end
  if ty.t ~= t or (opt and not ty.opt) then
    fail("T03", at, "ui." .. kind .. " " .. prop .. "=" .. q(name) .. " is " .. tname(ty),
         opt and "an optional " .. t or "an " .. t, tname(ty), fix)
  end
  return ty
end

-- a child of ui.panes holds its size in state or grows: start= is desk units, or names an int
-- state its host writes (a start that depends on the area or the cart: a build reads no state)
local function sized(kind, key, o, at)
  if o.size ~= nil then
    if o.start == nil then
      fail("N01", at, "ui." .. kind .. "(" .. q(key) .. ") size=" .. q(o.size) .. " has no start", "start = 340",
           "none", "start = 340: where it is until the user drags it")
    end
  end
end

local function pane_key(kind, key, at)
  if type(key) ~= "string" or not key:match("^[%a_][%w_]*$") then
    fail("N01", at, "ui." .. kind .. "'s key is " .. describe(key), "a word: ui." .. kind .. "(\"side\", { ... }, function() ... end)", describe(key))
  end
end

-- panes side by side ("row") or stacked ("col"): each child a ui.pane or a ui.panes, which holds
-- its size (size= an optional int state, start= until the user drags it) or grows (grow = true);
-- exactly one grows. A divider between two children is dragged by the user, and its let-go
-- writes the sizes beside it into their states. The outermost panes may name focused=, an
-- optional text state the engine writes with the key of the pane the keys reach (a press, a
-- focus moved into it), and grown=, an optional text state holding the key of the pane grown
-- over the others, absent while none is.
function T.panes(dir, ...)
  local at = where()
  local args = table.pack(...)
  local n = node("panes", at)
  local from = 1
  if type(args[1]) == "string" then pane_key("panes", args[1], at); n.o_key = args[1]; from = 2 end
  local o, body = tail("panes", args, from, at)
  if o ~= nil and type(o) == "table" and o.dir ~= nil then
    fail("N01", at, "ui.panes takes its dir first", "ui.panes(\"row\", { ... }, body)", "dir in its props")
  end
  if o ~= nil and (type(o) ~= "table" or getmetatable(o) ~= nil) then check_opts("panes", o, at) end
  if dir == nil then fail("N01", at, "ui.panes has no dir", "ui.panes(\"row\", { ... }, body), or \"col\"", "none") end
  local props = {}
  for k, v in pairs(o or {}) do props[k] = v end
  props.dir = dir
  n.o = check_opts("panes", props, at)
  if n.o.min ~= nil then
    fail("E00", at, "the C engine does not draw ui.panes' min yet", "min on a ui.pane", "min", "drop it")
  end
  sized("panes", n.o_key or "panes", n.o, at)
  if n.o_key then n.o.key = n.o_key end
  run_body(n, body)
  return n
end

-- one pane of ui.panes: size= names an optional int state the engine writes when a divider beside
-- it is let go (absent: start=), or grow = true takes what is left. min= is its least { w, h }, or
-- by tab ({ VALUE = { w, h }, _ = { w, h } }: the largest of its offered tabs'). tabs= names an
-- enum whose ui.switch is its body, labels= that enum's table; its header shows them, offered= a
-- condition a value (a value whose condition fails has no tab; a pane left with none is not
-- shown). head = false: no header, the body is the pane's whole rect.
function T.pane(key, ...)
  local at = where()
  local n = node("pane", at)
  pane_key("pane", key, at)
  local o, body = tail("pane", table.pack(...), 1, at)
  n.o = check_opts("pane", o, at)
  local min = type(n.o.min) == "table" and n.o.min[1] == nil and next(n.o.min) ~= nil and n.o.min or nil
  if n.o.min ~= nil and not min and not (#n.o.min == 2 and math.type(n.o.min[1]) == "integer" and math.type(n.o.min[2]) == "integer") then
    fail("N01", at, "ui.pane(" .. q(key) .. ") min is " .. describe(n.o.min), "two ints, { w, h }, or a pair a tab", describe(n.o.min))
  end
  sized("pane", key, n.o, at)
  if n.o.size == nil and not n.o.grow then
    fail("N01", at, "ui.pane(" .. q(key) .. ") neither holds a size nor grows", "size and start, or grow", "neither",
         "size = \"name\", start = 340; or grow = true on the one that takes the rest")
  end
  local ty = n.o.tabs and pane_state("pane", "tabs", n.o.tabs, "enum", false, at, n.o.tabs .. " = ui.enum(...) in the state")
  if n.o.labels ~= nil then rule("cover", at, "ui.pane", key, n.o.labels, words_of(n.o.labels), {}) end
  for _, p in ipairs({ "offered", "min" }) do
    local v = p == "min" and min or n.o.offered
    if v ~= nil then
      if not ty then
        fail("N01", at, "ui.pane(" .. q(key) .. ") " .. p .. " by tab with no tabs", "tabs = an enum's name", "none",
             p == "min" and "min = { 64, 48 }" or "shown = ...")
      end
      for x, w in pairs(v) do
        if not ty.set[x] and not (p == "min" and x == "_") then
          fail("N01", at, "ui.pane(" .. q(key) .. ") " .. p .. " names " .. describe(x) .. ", not a tab",
               "one of " .. table.concat(ty.values, ", "), describe(x))
        end
        if p == "min" and not (type(w) == "table" and #w == 2 and math.type(w[1]) == "integer" and math.type(w[2]) == "integer") then
          fail("N01", at, "ui.pane(" .. q(key) .. ") min holds " .. describe(w) .. " for " .. q(x), "two ints, { w, h }", describe(w))
        end
      end
    end
  end
  n.o.key = key
  if body then run_body(n, body) end
  return n
end

-- the buttons the shown tab lends: a pane's header on the desk, the head row on a handheld
function T.tools(key, ...)
  local at = where()
  local n = node("tools", at)
  pane_key("tools", key, at)
  local o, body = tail("tools", table.pack(...), 1, at)
  n.o = check_opts("tools", o, at)
  n.o.key = key
  run_body(n, body)
  return n
end

-- a rect the app draws itself: draw(x, y, w, h) is called inside each
-- frame, with the cart's own verbs, and writes no state; a canvas that
-- stands in a model's row (a rows list's body, or a table's child, which
-- draws the table's rows, row= tall) is handed that row too:
-- draw(x, y, w, h, row), the row read-only
function T.canvas(key, o)
  local at = where()
  local n = node("canvas", at)
  if type(key) ~= "string" or not key:match("^[%a_][%w_]*$") then
    fail("N01", at, "ui.canvas's key is " .. describe(key), "a word: ui.canvas(\"dial\", { draw = draw })", describe(key))
  end
  n.o = check_opts("canvas", o, at)
  if n.o.draw == nil then fail("N01", at, "ui.canvas(" .. q(key) .. ") has no draw", "draw = function(x, y, w, h) ... end", "none") end
  if n.o.pointer ~= nil then use_action(n.o.pointer, "pointer", at, "ui.canvas(" .. q(key) .. ")'s pointer", false) end
  if n.o.keys ~= nil and type(n.o.keys) ~= "function" then
    fail("N01", at, "ui.canvas(" .. q(key) .. ")'s keys is " .. describe(n.o.keys),
         "keys = function() ... return took end, reading btnp() and keyp()", describe(n.o.keys))
  end
  n.o.key = key
  return n
end

-- names an app no longer has, each with its replacement
local function retired(what, instead)
  return function() fail("N04", nil, what .. " is retired", instead, what, instead) end
end
T.at = retired("ui.at", "the engine lays out: ui.row, ui.foot, an anchor")
T.peek = retired("ui.peek", "state the engine writes")
T.scope = retired("ui.scope", "rows by kind, or a switch")
T.cell = retired("ui.cell", "ui.state { ... }")
T.key = retired("ui.key", "keys = { \"role:NAME\" } on the action")
T.per = retired("ui.per", "a template")
T.fmt = retired("ui.fmt", "a template's |fmt")
T.ref = retired("ui.ref", "a template")
T.rebuild = retired("ui.rebuild", "a template, a condition, a switch or rows")
T.head = retired("ui.head", "a tools node")
T.text = retired("ui.text", "ui.label(TEXT, { face = ..., size = \"fit\" })")
local function not_here(what, instead)
  return function() fail("N01", nil, what .. " is not in the UI tree API", instead, what, instead) end
end
T.run = not_here("ui.run", "the first page ui.page registers opens")
T.list = not_here("ui.list", "ui.rows(MODEL, { current = ..., check = true }, function() ui.link(...) end)")
T.on = not_here("ui.on", "the handler is the third argument of ui.action or the second of ui.hook")

-- identity: a node's key is its head where that is a name, else its kind and a
-- number (two siblings with one key the engine refuses, N02)
local function ident(k)
  if k.o.key then return k.o.key end
  if k.kind == "item" then return k.action end
  if k.kind == "seg" or k.kind == "text_view" or k.kind == "tabs" then return k.a[2] end
  if k.kind == "table" then return k.a[1] end
  if k.kind == "button" or k.kind == "link" then return k.action end
  if k.kind == "toggle" or k.kind == "slider" or k.kind == "field" then return k.a[2] end
  if k.kind == "rows" then return k.a[1] end
  return nil
end
local function finish(n, path)
  n.path = path
  for i, k in ipairs(n.kids) do
    k.rkey = ident(k) or k.kind .. "#" .. (i - 1)        -- a node with no key: its kind and place
    -- the engine's id: the keys from the page, an unkeyed node by its place
    -- alone (an id is at most 31 bytes, F-17)
    finish(k, path .. "/" .. (ident(k) or tostring(i - 1)))

  end
  for v, c in pairs(n.built or {}) do finish(c, path .. "/" .. v) end
  if n.body then finish(n.body, path) end
  for _, c in pairs(n.cases or {}) do finish(c, path) end
end

-- -- pages, the commit and the commands --------------------------------------------------

local ROOMS = __ui_rooms
__ui_rooms = nil
local TEXT_SIZE = __ui_text_size
__ui_text_size = nil

local BUILT = nil               -- the page under build

-- whether page `p` is the one shown with none of the app's under it: its first, or the place ui.go showed,
-- which the stack holds over the first
local function at_place(p) return p == stack[1] or p == stack[2] and p.place == true end

-- the room of page `p`: that of the app's first page, or of one over it, which has the console's bar
local function room_of(p)
  if not ROOMS then return SYS.w or W or 320, SYS.h or H or 240, 1 end
  local w, h, w1, h1, cs, fs = ROOMS()
  local step = cs % fs == 0 and cs // fs or cs / fs
  if p.def.bar == false or p.beside or at_place(p) then return w, h, step end
  return w1, h1, step
end

function T.room()
  if not BUILT then
    fail("N03", where(), "ui.room() outside a page's build", "in the build of the page whose room it is", "outside it",
         "a build that asked runs again when its room is another")
  end
  local w, h, step = room_of(BUILT)
  BUILT.w, BUILT.h, BUILT.step = w, h, step
  return w, h, step
end

-- the room a text takes as a label, in the unit of ui.room(); a build that asked runs again in another
-- theme or text size
local FACES = { ui = true, title = true, mono = true, caption = true, result = true, display = true }
function T.text_size(text, o)
  o = o or {}
  if not BUILT then gate(OP_ASK, "text_size", where()) end
  for k in pairs(o) do
    if k ~= "face" and k ~= "scale" and k ~= "w" then
      fail("T03", where(), "ui.text_size has no " .. show(k) .. "=", "face=, scale=, w=", show(k))
    end
  end
  local face, scale, w = o.face or "ui", o.scale or 1, o.w or 0
  if type(text) ~= "string" or not FACES[face] or math.type(scale) ~= "integer" or math.type(w) ~= "integer" then
    fail("T03", where(), "ui.text_size(text, { face =, scale =, w = })", "a text, a face's name and whole numbers",
         table.concat({ describe(text), show(face), show(scale), show(w) }, ", "))
  end
  if BUILT then BUILT.look, BUILT.fs = theme.gen(), SYS.fs end
  if not TEXT_SIZE then return 6 * scale * #text, 8 * scale end
  return TEXT_SIZE(text, face, scale, w)
end

-- whether what page `p` was built from moved since, for `of` to show: its room, where it asked, the
-- theme or the text size, where it asked for a text's, or a state of its reads=
local function stale(p, of)
  if p.look and (p.look ~= theme.gen() or p.fs ~= SYS.fs) then return true end
  if p.w then
    local w, h, step = room_of(of or p)
    if p.w ~= w or p.h ~= h or p.step ~= step then return true end
  end
  for _, k in ipairs(p.def.reads or {}) do
    if p.vers[k] ~= (VER[k] or 0) then return true end
  end
  return false
end

local function build_page(p)
  local root = setmetatable({ kind = "page", a = { p.def.title },
                              o = { status = p.def.status, world = p.def.world, back = p.def.back, rect = p.def.rect,
                                    bar = p.def.bar, stay = p.def.stay,
                                    beside = p.def.beside and table.concat({ p.def.name, p.def.beside[1] or "",
                                                                             p.def.beside[2] or "" }, "\n") },
                              kids = {}, at = p.def.at }, NodeMT)
  building, BUILT = p.def.name, p
  p.w, p.look, p.vers = nil, nil, {}
  for _, k in ipairs(p.def.reads or {}) do p.vers[k] = VER[k] or 0 end
  local ran = BACK.runs(RUN_BUILD)
  local ok, err = pcall(run_body, root, p.def.fn)
  BACK.runs(ran)
  building, BUILT = nil, nil
  if not ok then error(err, 0) end
  finish(root, p.def.name)
  p.root = root
  trace("build", p.def.name, "page (builds " .. T.stats.builds .. ")")
end

local function page_def(name, at)
  local p = PAGES[name]
  if not p then
    fail("P01", at, "no page named " .. describe(name), "one of " .. table.concat(PAGE_ORDER, ", "), describe(name),
         "ui.page(\"" .. tostring(name) .. "\", build)")
  end
  return p
end

-- the event a canvas's pointer handler is handed: kind ("down", "drag",
-- "up"), x and y in the canvas, source ("touch"), row (the list row it
-- stands in, else nil); read-only
local EvMT = { __newindex = function(_, k)
  fail("S03", where(), "an event is read-only (ev." .. tostring(k) .. " = ...)", "a read", "a write",
       "a canvas handler reads the event; it writes state")
end }
local function event(kind, x, y, source, row)
  return setmetatable({}, { __index = { kind = kind, x = x, y = y, source = source, row = row },
                            __newindex = EvMT.__newindex })
end

local function fire(name, from, ...)
  if name == nil then return end
  queue[#queue + 1] = { a = ACTIONS[name], args = table.pack(...), from = from }
end
-- an action the C engine fired: its `from` names the page already
local function fire_placed(name, from, ...)
  queue[#queue + 1] = { a = ACTIONS[name], args = table.pack(...), from = from, placed = true }
end
local function fire_fn(fn, label, from) queue[#queue + 1] = { fn = fn, label = label, from = from } end


-- the page on top noted: the node that has the focus is where it is back once it shows again
local function leave()
  local name = R.focused
  if name == "" then name = nil end
  local top = stack[#stack]
  if top then top.refocus, top.refocus_name = R.focused, name end
  return name
end

-- `rec` on top now
local function show_page(rec)
  rec.fresh = 1
  if rec.def.shown then fire(rec.def.shown, "the page shown") end      -- run before the frame that draws it
  GEN = GEN + 1
end

-- where in the stack page `p` is open, if it is
local function open_at(p)
  for i = #stack, 1, -1 do if stack[i].def == p then return i end end
end

function T.push(name, row)
  local at = where()
  gate(OP_COMMAND, "push", at)
  local p = page_def(name, at)
  if p.arg then
    if row == nil then
      fail("P04", at, "the page " .. q(name) .. " takes a row of " .. q(DECL[p.arg].model), "ui.push(\"" .. name .. "\", row)", "none")
    end
    local m = model_of(DECL[p.arg].model)
    local key = type(row) == "table" and row[m.key] or row
    if not m.index[key] then
      fail("P04", at, "ui.push(" .. q(name) .. ") hands " .. describe(row) .. ", which is no row of " .. q(m.name),
           "a row of " .. q(m.name), describe(row))
    end
    setv(p.arg, key, "push " .. name, at)
    row = key
  elseif row ~= nil then
    fail("P04", at, "the page " .. q(name) .. " takes no argument", "ui.push(\"" .. name .. "\")", describe(row),
         "arg = \"A_ROW_OF\" on ui.page")
  end
  local name = leave()
  local held = not p.arg and open_at(p)                   -- open once, but for one a row each
  if held and held > 1 then table.remove(stack, held) end
  stack[#stack + 1] = { def = p, arg = row }              -- the row its arg= holds while it shows
  show_page(stack[#stack])
  trace("page", "push", "page " .. #stack .. (name and ", opened from " .. q(name) or ""))
end
function T.pop()
  local at = where()
  gate(OP_COMMAND, "pop", at)
  if in_handler == "tick" then                        -- the game's own code closes every page
    for i = #stack, 1, -1 do stack[i] = nil end
    GEN = GEN + 1
  elseif #stack > 1 then
    local under = stack[#stack - 1]
    trace("page", "back", "page " .. (#stack - 1) .. (under.refocus_name and ", focus back to " .. q(under.refocus_name) or ""))
    stack[#stack] = nil
    R.focused = under.refocus or ""                   -- where focus goes: a page pushed now comes back to it
    local arg = under.def.arg                         -- the page under shows the row it was pushed with,
    if arg and under.arg ~= nil and model_of(DECL[arg].model).index[under.arg] then   -- while it stands
      setv(arg, under.arg, "back", at)
    end
    show_page(under)
  elseif GAME_CLOCK then
    stack[1] = nil                                    -- a game's last page: the game goes on
    GEN = GEN + 1
  else
    fail("P05", where(), "ui.pop() on the app's first page", "a page ui.push opened", "the first page")
  end
end

-- the page a place of the app's: the only one open, but that Back from it leads to the app's first
function T.go(name)
  local at = where()
  gate(OP_COMMAND, "go", at)
  if GAME_CLOCK then fail("N09", at, "ui.go in a game", "an app's page", "a game's", "ui.push opens a page over the game") end
  local p = page_def(name, at)
  if p.arg then
    fail("P04", at, "the page " .. q(name) .. " takes a row of " .. q(DECL[p.arg].model), "a page with no arg=", "ui.go", "ui.push")
  end
  local first = stack[1].def == p
  if #stack == 1 and first then return end
  local held = stack[2] and stack[2].place and stack[2].def == p and stack[2]
  if held and #stack == 2 then return end
  leave()
  for i = #stack, 2, -1 do stack[i] = nil end
  if first then held = stack[1] else stack[2] = held or { def = p, place = true } end
  R.focused = held and held.refocus or ""
  show_page(stack[#stack])
  trace("page", "go", "page " .. q(name))
end

function T.close(name)
  local at = where()
  gate(OP_COMMAND, "close", at)
  local i = open_at(page_def(name, at))
  if not i then return false end
  if i == 1 or stack[i].place then
    fail("P05", at, "ui.close(" .. q(name) .. ") on the place shown", "a page ui.push opened", "the place", "ui.go shows another")
  end
  if i == #stack then T.pop() else table.remove(stack, i) end
  return true
end

function T.pages()
  gate(OP_ASK, "pages", where())
  local out = {}
  for i, p in ipairs(stack) do
    if i > 1 or not (stack[2] and stack[2].place) then out[#out + 1] = p.def.name end
  end
  return out
end

local function key_arg(a, key, at, what)
  if a.takes == "arg" then
    if not (type(key) == "string" or math.type(key) == "integer") then
      fail("A02", at, what .. " " .. q(a.name) .. " takes an arg and is handed " .. describe(key), "a text or an int", describe(key),
           what .. "(" .. (what == "ui.after" and "ms, " or "") .. "\"" .. a.name .. "\", key)")
    end
  elseif key ~= nil then
    fail("A02", at, what .. " hands " .. describe(key) .. " to " .. q(a.name) .. ", which takes " .. q(a.takes), "nothing",
         describe(key), "{ takes = \"arg\" } on " .. a.name .. ", or no key")
  end
end

-- the console's clock in ms since the app began (the cart's time()); a
-- host with no clock counts frames
local function now_ms()
  if GAME_CLOCK then return GAME_CLOCK() end
  local t = type(time) == "function" and time() or nil
  if type(t) == "number" then return math.floor(t) end
  return frame_no * 1000 // 30
end

-- a timer's key is its identity: a second timer of one key replaces the
-- first; a timer with no key is keyed by its action
function T.after(ms, name, key)
  local at = where()
  gate(OP_COMMAND, "after", at)
  if math.type(ms) ~= "integer" or ms < 0 then
    fail("N01", at, "ui.after's delay is " .. describe(ms), "an int of milliseconds", describe(ms), "ui.after(1200, \"NAME\")")
  end
  local a = ACTIONS[name] or use_action(name, "none", at, "ui.after", false)
  key_arg(a, key, at, "ui.after")
  local id = key ~= nil and key or name
  local replaced = ""
  for i = #timers, 1, -1 do
    if timers[i].id == id then table.remove(timers, i); replaced = ", replacing the timer keyed " .. show(id) end
  end
  local beat = in_handler == name
  timers[#timers + 1] = { at = now_ms() + ms, name = name, key = key, id = id, beat = beat }
  trace("timer", name, (key ~= nil and show(key) .. " " or "") .. "in " .. ms .. " ms" .. replaced .. "   (in " .. in_handler .. ")", beat)
end

-- a timer cancelled runs nothing: KEY is the key it was armed with, or its
-- action's name for one armed with none (F-41)
function T.cancel(key)
  local at = where()
  gate(OP_COMMAND, "cancel", at)
  if key == nil then fail("N01", at, "ui.cancel names no timer", "a timer's key, or its action's name", "nil") end
  for i = #timers, 1, -1 do
    if timers[i].id == key then
      trace("timer", timers[i].name, show(key) .. " cancelled   (in " .. in_handler .. ")")
      table.remove(timers, i)
    end
  end
end

-- a work: a step the engine runs once a frame while `due` holds, after the frame's input and
-- paint; a step past its budget (ms) is counted in the trace's line for the run
function T.work(name, fn, due, o)
  local at = where()
  no_build("ui.work", at)
  o = o or {}
  local opts = { due = due }
  if type(o) == "table" then for k, v in pairs(o) do opts[k] = v end else opts = o end
  rule("work", at, name, fn, arity(fn), opts)
  claim(name, "work", at)
  WORKS[#WORKS + 1] = { name = name, fn = fn, due = due, budget = o.budget or 4, unit = o.unit, at = at }
end

-- the clock a work's step is timed on, in ms
local function clock_ms()
  local t = type(time) == "function" and time() or nil
  return type(t) == "number" and t or 0
end

-- each live work whose due= holds: one step, as a handler; one trace line when a run of
-- frames begins and one when it ends, not one a step
local function run_works()
  local ran = false
  for _, w in ipairs(WORKS) do
    if live(w) then
      local run = w.run
      if not BACK.due(w.name) then
        if run then
          local wrote = sorted_keys(run.wrote)
          trace("work", w.name, string.format("ended: %d steps over %d frames, %.1f ms, %d over budget; wrote %s",
                                              run.steps, run.frames, run.ms, run.over,
                                              #wrote > 0 and table.concat(wrote, ", ") or "nothing"))
          w.run = nil
        end
      else
        if not run then
          run = { frames = 0, steps = 0, ms = 0.0, over = 0, wrote = {} }
          w.run = run
          trace("work", w.name, "due (" .. w.due .. "), budget " .. w.budget .. " ms a frame")
        end
        ran = true
        run.frames = run.frames + 1
        local vers = {}
        for k, v in pairs(VER) do vers[k] = v end
        local t0 = clock_ms()
        handling("work " .. w.name)
        TRACE_OFF = true
        local ok, e = pcall(w.fn)
        handling(nil)
        TRACE_OFF = false
        if not ok then error(e, 0) end
        local ms = clock_ms() - t0
        run.steps, run.ms = run.steps + 1, run.ms + ms
        if ms > w.budget then run.over = run.over + 1 end
        for k, v in pairs(VER) do if vers[k] ~= v then run.wrote[k] = true end end
      end
    end
  end
  return ran
end

-- a service reaches the app by posting a hook, run before the next frame
function T.post(name, arg)
  local at = where()
  gate(OP_POST, "post", at)
  local a = ACTIONS[name]
  if not a or not a.hook then
    fail("A01", at, "ui.post names " .. describe(name) .. ", which is no hook", "a hook", a and "the action " .. q(name) or describe(name),
         "ui.hook(\"" .. tostring(name) .. "\", handler, { takes = \"arg\" })")
  end
  key_arg(a, arg, at, "ui.post")
  local from = in_handler and "post in " .. in_handler or "post from outside a handler"
  posted[#posted + 1] = { a = a, args = arg ~= nil and table.pack(arg) or { n = 0 }, from = from }
  trace("post", name, (arg ~= nil and show(arg) or "") .. "   (" .. from .. ")")
end

function T.focus(key)
  local at = where()
  if key == nil then
    fail("N04", at, "ui.focus() reads focus back", "ui.focus(KEY), a command", "a read", "\"{@focus}\" in a template")
  end
  if type(key) ~= "string" then fail("N01", at, "ui.focus's key is " .. describe(key), "a node's key", describe(key)) end
  gate(OP_COMMAND, "focus", at)
  R.pending_focus = { key = key, at = at }
end

T.sys = setmetatable({}, {
  __index = function(_, k)
    gate(OP_ASK, "sys", where())
    if SYS_T[k] == nil then fail("T02", where(), "ui.sys has no " .. q(k), "one of " .. table.concat(sorted_keys(SYS_T), ", "), q(k)) end
    if k == "focus" then return SYS.focus end
    local desk, w, h = false, 0, 0
    if BACK.place then desk, w, h = BACK.place() end    -- as the page's @desk and @wide answer
    if k == "desk" then return desk elseif k == "handheld" then return not desk end
    return (w * 3 > h * 4) == (k == "wide")
  end,
  __newindex = function(_, k) fail("S03", where(), "a write into ui.sys." .. tostring(k), "a read", "a write") end,
})

-- -- the keys ----------------------------------------------------------------------
--
-- ui.key(): the frame's key event, as a Python app's input carries it (its key_event): the
-- code (the byte the key types with Shift applied and Ctrl not, else one of ui.F1 .. ui.END
-- for a key that types none; 0 none), the modifiers held with it (ui.CTRL, ui.SHIFT, ui.ALT,
-- ui.SUPER) and whether this tick is its press. ui.mods(): the modifiers held now. The run's
-- moycore hands them (__moy_key); a build reads neither (B01).
local KEYF = __moy_key
__moy_key = nil
T.CTRL, T.SHIFT, T.ALT, T.SUPER = 1, 2, 4, 8
T.F1, T.LEFT, T.RIGHT, T.UP, T.DOWN, T.PGUP, T.PGDN, T.HOME, T.END =
  0x101, 0x110, 0x111, 0x112, 0x113, 0x114, 0x115, 0x116, 0x117

function T.key()
  gate(OP_ASK, "key", where())
  if not KEYF then return 0, 0, false end
  local ev, press = KEYF()
  return ev & 0xFFFF, ev >> 16, press ~= 0
end

function T.mods()
  gate(OP_ASK, "mods", where())
  if not KEYF then return 0 end
  local _, _, mods = KEYF()
  return mods
end

-- the page a site was on, by its title; an overlay's site names its overlay
local function page_title(p)
  local t = p and p.root and BACK.text(p.root.a[1] or "") or ""
  return t ~= "" and t or (p and p.def.name or "")
end
local function where_on(from)
  if from:find(" dialog ", 1, true) or from:find("^timer") or from:find("^the ") then return "" end
  return " on " .. q(page_title(stack[#stack]))
end

-- the actions and hooks queued, run; whether any was
local function run_queue()
  local ran = queue[1] ~= nil
  while queue[1] do               -- again for what the batch queued: a page's shown=
    local q_ = queue
    queue = {}
    for _, h in ipairs(q_) do
      T.stats.handlers = T.stats.handlers + 1
      if h.a then
        local a = h.a
        if a.row and h.args.n == 0 then
          local m = model_of(DECL[a.row].model)
          local key = V[a.row]
          if key ~= nil then h.args = table.pack(frozen(m.rows[m.index[key]], "row " .. q(key) .. " of " .. q(m.name), m.ty)) end
        end
        if a.takes == "none" then h.args = { n = 0 } end
        if a.when and not BACK.holds(a.name) then
          trace("skip", a.name, "from " .. h.from .. " (when " .. a.when .. " is false)")
        elseif a.row and h.args.n == 0 then
          trace("skip", a.name, "from " .. h.from .. " (" .. a.row .. " holds no row)")
        elseif not live(a) then
          trace("skip", a.name, "from " .. h.from .. " (its unit " .. a.unit .. " is not shown)")
        elseif a.push then
          trace("action", a.name, "from " .. h.from .. (h.placed and "" or where_on(h.from)))
          handling(a.name)
          T.push(a.push)
          handling(nil)
        else
          trace("action", a.name, "from " .. h.from .. (h.placed and "" or where_on(h.from)), h.beat)
          handling(a.name)
          a.fn(table.unpack(h.args, 1, h.args.n))
          handling(nil)
        end
      else
        handling(h.label)
        h.fn()
        handling(nil)
      end
    end
  end
  return ran
end

-- one action's or hook's handler, run as a frame's queue runs it, with no
-- page drawn: the checker's run of what a build never reaches
function T._fire(name, ...)
  local a = ACTIONS[name]
  if not a then fail("A01", where(), q(name) .. " is no action or hook", "a declared name", q(name)) end
  handling(name)
  local ok, e = pcall(a.fn, ...)
  handling(nil)
  if not ok then error(e, 0) end
end

function _layout(w, h, fs) SYS.fs = fs or 1 end
SYS.fs = 1

local opened = false
local function open()
  seal()
  if not APP then fail("D04", "load", "the app has no ui.app declaration", "ui.app(TITLE, { icon = ... })", "none",
                       "ui.app(\"Counter\", { icon = \"calc\" })") end
  if not PAGE_ORDER[1] then fail("P01", "load", "the app registers no page", "ui.page(NAME, BUILD)", "none") end
  for i = #stack, 1, -1 do stack[i] = nil end
  stack[1] = { def = PAGES[PAGE_ORDER[1]], fresh = 1 }
  local h = ACTIONS.opened
  if h and h.hook then
    local arg = rawget(_G, "UI_LAUNCH") or ""
    T.stats.handlers = T.stats.handlers + 1
    trace("action", "opened", "from the engine (open)")
    handling("opened")
    if h.takes == "arg" then h.fn(arg) else h.fn() end
    handling(nil)
  end
end

local look = -1                 -- the theme's `gen` the pages were last drawn in

-- a frame's start: another theme's hook, the posts made since the last and the timers due, run
local function start()
  local gen = theme.gen()
  if gen ~= look then
    if look ~= -1 and ACTIONS.themed and ACTIONS.themed.hook then fire("themed", "the theme") end
    look = gen
  end
  for _, p in ipairs(posted) do queue[#queue + 1] = p end
  posted = {}
  for i = #timers, 1, -1 do
    local t = timers[i]
    if now_ms() >= t.at then
      if t.key ~= nil then fire(t.name, "timer " .. show(t.key), t.key) else fire(t.name, "timer") end
      queue[#queue].beat = t.beat
      table.remove(timers, i)
    end
  end
  run_queue()
end

local started = false           -- this tick's start ran, in _update
local shown = -1                -- GEN as the last frame drew it

-- a tick: what fell due runs whether the frame draws or not (runtime/run/player_face.py's
-- AppFace.rest), which it owes where that moved what the page shows
function _update()
  if not opened then return end
  start()
  started = true
  if BACK.tick then BACK.tick(stack[#stack]) end
  if GEN ~= shown or R.pending_focus then BACK.moved() end
end

function _draw()
  frame_no = frame_no + 1
  T.stats.frames = T.stats.frames + 1
  if not opened then opened = true; open() end
  if not started then start() end
  started = false
  shown = GEN
  BACK.frame(stack[#stack])
  run_queue()
  if run_works() or GEN ~= shown or R.pending_focus then BACK.moved() end
end

-- -- the checker's entry: every page and case built, then lowered into the engine's store ---

function T._check()
  local report = { errors = {}, pages = {} }
  local function err(e) report.errors[#report.errors + 1] = e end
  local ok, e = pcall(seal)
  if not ok then err(e) return report end
  if not APP and not GAME_CLOCK then
    err("error[D04] load: the app has no ui.app declaration; fix: ui.app(\"TITLE\", { icon = \"...\" }) (expected an app declaration, found none)")
  end
  if not PAGE_ORDER[1] then err("error[P01] load: the app registers no page; fix: ui.page(NAME, BUILD) (expected a page, found none)") end
  report.dumps = {}
  local made, e1 = pcall(BACK.declare)
  if not made then err(e1) end
  for _, name in ipairs(PAGE_ORDER) do
    local p = { def = PAGES[name] }
    local ok2, e2 = pcall(build_page, p)
    if ok2 then
      report.pages[name] = p.root
      if made then
        local ok3, d = pcall(BACK.check, p)
        if ok3 then report.dumps[name] = d else err(d) end
      end
    else err(e2) end
  end
  report.actions, report.state_at, report.decl, report.page_order = ACTIONS, STATE_AT, DECL, PAGE_ORDER
  report.labels = LABELS
  return report
end

-- the layer's own tables, which tests/test_uitree_contract.py holds against
-- the contract table both layers obey
function T._contract()
  return { own = OWN, child = CHILD }
end

-- what a back end reads and writes of the layer; it takes the table and
-- clears it before a cart's own scripts run
T._in = {
  T = T, V = V, VER = VER, DECL = DECL, ACTIONS = ACTIONS, ACTION_ORDER = ACTION_ORDER, LABELS = LABELS,
  KEYMAP = KEYMAP, KEYS_ON = KEYS_ON, live = live, SYS = SYS, STOPS = STOPS, DERIVES = DERIVES, WORKS = WORKS, PAGES = PAGES, PAGE_ORDER = PAGE_ORDER, stack = stack, R = R,
  BACK = BACK, ModelMT = ModelMT, PICS = PICS, BACK_PICS = BACK_PICS,
  fail = fail, q = q, show = show, trace = trace,
  frozen = frozen, event = event, setv = setv, fire = fire, fire_placed = fire_placed, fire_fn = fire_fn, build_page = build_page, stale = stale, at_place = at_place, page_title = page_title,
  model_of = model_of, touched = touched, bump = function() GEN = GEN + 1 end,
  RUN = RUN, SKIN = SKIN, seal = seal, start = start, run_queue = run_queue, timers = timers,
  game = function(clock) OWNER, GAME_CLOCK = 32, clock end, game_clock = function() return GAME_CLOCK end,
  -- fn(...) run as a handler named `label` (its writes allowed), its answer returned
  as_handler = function(label, fn, ...)
    handling(label)
    local ok, r = pcall(fn, ...)
    handling(nil)
    if not ok then error(r, 0) end
    return r
  end,
}

ui = T
