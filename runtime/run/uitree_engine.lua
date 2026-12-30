-- The UI tree layer's C back end (runtime/run/uitree.lua is the layer): each
-- page the layer builds and checks is lowered into the C engine
-- (native/moy_uitree, through native/moycore/moycore_uitree.h's store), one
-- node call a node and one prop call a prop, the way runtime/uitree/uitree_c.py
-- lowers a Python app's; each frame is then one call into C, which lays the
-- page out, draws it into the run's canvas, moves focus and draws the hints,
-- and hands back what the user did as events: a control's writes, pulled into
-- the layer's state, and the actions to run, queued for the layer's handlers.
-- A handler's writes are pushed to the engine's slots before the next frame.
-- What the engine does not draw is an error (E00), never drawn wrong. The
-- Player loads this after the layer (runtime/run/lua_ext.py).

local I = ui._in
ui._in = nil
local NEW = __moy_uitree
__moy_uitree = nil
local V, VER, DECL, ACTIONS, ACTION_ORDER = I.V, I.VER, I.DECL, I.ACTIONS, I.ACTION_ORDER
local LABELS, KEYMAP, DERIVES, WORKS, stack, R = I.LABELS, I.KEYMAP, I.DERIVES, I.WORKS, I.stack, I.R
local PAGES, PAGE_ORDER = I.PAGES, I.PAGE_ORDER
local fail, q, trace, frozen, fire, fire_fn = I.fail, I.q, I.trace, I.frozen, I.fire, I.fire_fn
local fire_placed, event = I.fire_placed, I.event
local build_page, stale, touched, T = I.build_page, I.stale, I.touched, I.T
local RUN = I.RUN
local KEYS_ON, live = I.KEYS_ON, I.live
local PICS, BACK_PICS = I.PICS, I.BACK_PICS

-- the engine's numbers (native/moy_uitree/moy_uitree.h)
local BOOL, INT, NUM, TEXT, ENUM, ROWOF, MODEL = 1, 2, 3, 4, 5, 6, 7
-- or'ed into a state's type: an optional one (ui.opt), which a site that takes one asks for
local OPTIONAL = 0x80
local EV_ACTION, EV_WRITE, EV_CELL, EV_DOC, EV_CELLS = 1, 2, 3, 4, 5
local LEFT, OWES = 0x100000, 0x200000    -- UIT_RUN_LEFT, UIT_RUN_OWES: a game's page left by B; another pass due
local F_BAND, F_TRACE, F_PAGES, F_BACK, F_PEEK = 4, 16, 256, 65536, 524288
local A_HOOK, A_ROLE_CONFIRM, A_ROLE_BACK, A_ROLE_MORE, A_ROLE_MENU = 1, 2, 4, 32, 512
-- the verbs' roles, whose keys the engine binds per input (uit_role_keys)
local VERB_ROLES = { ["role:rename"] = 1024, ["role:new"] = 2048, ["role:duplicate"] = 4096,
                     ["role:delete"] = 8192, ["role:search"] = 16384,
                     ["role:swipe_left"] = 32768, ["role:swipe_right"] = 65536 }
local E_CHECK = -6
local KINDS = { page = 1, group = 2, label = 3, info = 4, link = 5, button = 6, toggle = 7, rows = 8, dialog = 9,
                seg = 10, slider = 11, field = 12, empty = 13, progress = 14, text_view = 15, scroll = 16, menu = 17,
                item = 18, split = 19, switch = 22, case = 23, table = 24, col = 25, foot = 26, popover = 30,
                canvas = 20, tabs = 21, cards = 27, card = 28, picture = 29, row = 32, panel = 38, rule = 40, note = 41, grid = 42,
                bubble = 43, month = 44, toast = 45, cells = 46, stepper = 47, hints = 48, items = 49,
                status = 33, tools = 31, text_editor = 34, panes = 35, pane = 36 }
-- an image is its text ("own:KEY"), which a card's image= hands the picture body
local BASE = { bool = BOOL, int = INT, number = NUM, text = TEXT, enum = ENUM, rowof = ROWOF, model = MODEL, image = TEXT }
local FIELD = { bool = BOOL, int = INT, number = NUM, text = TEXT, enum = TEXT, image = TEXT }
-- a prop whose value is a literal the dump prints as one (its Python repr)
local LIT = { kind = 1, wrap = 1, face = 1, size = 1, align = 1, alone = 1, span = 1, arg = 1, grow = 1, max = 1,
              secret = 1, commit = 1, look = 1, cur = 1, current = 1, check = 1, follow = 1, snap = 1, gutter = 1, filter = 1, dir = 1,
              icons = 1, rule = 1, flow = 1, edit = 1, find = 1, marks = 1, world = 1 }
-- a document's fields, as its model holds them (uitree.py's DOC_ORDER: their names' order), after
-- the row's key "doc"
local DOC_ORDER = { "can_redo", "can_undo", "col", "edits", "line", "lines", "match", "matches", "sel", "word" }
local DOC_TYPES = { can_redo = BOOL, can_undo = BOOL, word = TEXT }
local FIX = "leave it out of the page: the C engine refuses it by name"

local X = nil                   -- the store, made at the first frame
local SLOT, NAMES, TYPES = {}, {}, {}   -- a state's slot by name; the name and declaration by slot
local AIDX, ACTS = {}, {}       -- an action's index by name; the action by index
local LETTERS = {}              -- the letter keys the actions declare, as key codes
local PUSHED = {}               -- each state's write count as last pushed
local DOC_HELD = {}             -- each document state's document as the store holds it
local DUES = {}                 -- a work's name -> its due= in the store (uit_expr)
local EXPRS = {}                -- a page's templated title -> its uit_expr, which the layer's trace names the page by
local LOWERED = nil             -- the page whose tree the store holds
local DRAWS = {}                -- a canvas's node -> its draw
local CANVAS_KEYS = {}          -- a canvas's key -> { its keys=, the model of the list it stands in or nil, its handler label }
local POINTERS = {}             -- each canvas of the lowered page a pointer is routed to: { node, key, its pointer= action, in a popover or a dialog }
local UNITS, UNIT_NAMES = {}, {}  -- the lowered page's switch cases that are units: their nodes, and their units' names
local RUNNING = 0               -- what runs (uit_run's UIT_RUN_*), the store's once it is made
local PANE_KEY = {}             -- a pane's node -> its key
local PANE_ROOTS = {}           -- the outermost panes: { node, focused=, grown= }
local PANES = {}                -- a pane's or panes' node -> { key, size=, start=, grow=, its panes or nil }
local PANE_KIDS = {}            -- a pane's or panes' node -> the panes and panes nodes in it, in order
local PANE_CUR = nil            -- the key of the pane the keys reach
local FOCUS_SEEN = nil          -- the focus the workspace last followed
local FRAMED = nil              -- the outermost panes the last frame showed
local ENDS = {}                 -- a panes', a dialog's or a popover's node -> its place: a refusal at the build's end names it
local FRAMES = 0                -- the frames run
local HELD = nil                -- the canvas a press started on, held until its release

if NEW == nil then
  fail("E00", "load", "the C engine is not in this build", "a build with native/moy_uitree's Lua face", "none", FIX)
end

-- a refusal of the engine's at `at`: a mistake the contract names, or what it does not draw yet
local function check(r, what, at)
  if r >= 0 then return r end
  if r == E_CHECK then
    local fix = X:error_fix()
    fail(X:error_code(), at, what .. ": " .. X:error(), nil, nil, fix ~= "" and fix or nil)
  end
  fail("E00", at, "the C engine does not draw " .. what .. " yet (" .. X:error() .. ")", nil, nil, FIX)
end

local function sorted(t)
  local out = {}
  for k in pairs(t) do out[#out + 1] = k end
  table.sort(out)
  return out
end

-- -- declarations -----------------------------------------------------------------

local function declare()
  local names = sorted(DECL)
  for _, name in ipairs(names) do
    local ty = DECL[name]
    if ty.t == "record" then    -- a slot its presence (a bool), a slot each field, named "NAME.FIELD"
      local s = check(X:state(name, BOOL, nil), "the state " .. q(name), "load")
      SLOT[name], NAMES[s], TYPES[s] = s, name, ty
      for _, f in ipairs(ty.order) do
        local ft, fname = ty.fields[f], name .. "." .. f
        local fs = check(X:state(fname, BASE[ft.t], ft.t == "enum" and table.concat(ft.values, "\0") or nil),
                         "the state " .. q(fname), "load")
        SLOT[fname], NAMES[fs], TYPES[fs] = fs, fname, ft
      end
    elseif ty.t == "doc" then   -- its fields one row of a model of its own, the state a row_of of it
      check(X:state(name .. "#doc", MODEL, nil), "the state " .. q(name), "load")
      local s = check(X:state(name, ROWOF, nil), "the state " .. q(name), "load")
      SLOT[name], NAMES[s], TYPES[s] = s, name, ty
    elseif not BASE[ty.t] then
      fail("E00", "load", "the C engine does not hold the state " .. q(name) .. " (" .. ty.t .. ") yet", nil, nil, FIX)
    else
      local vals = ty.t == "enum" and table.concat(ty.values, "\0") or nil
      local s = check(X:state(name, BASE[ty.t] | (ty.opt and OPTIONAL or 0), vals), "the state " .. q(name), "load")
      SLOT[name], NAMES[s], TYPES[s] = s, name, ty
    end
  end
  for _, name in ipairs(names) do
    local ty = DECL[name]
    if ty.t == "model" then
      local types, key = {}, 0
      for i, f in ipairs(ty.order) do
        local ft = FIELD[ty.fields[f].t]
        if not ft then
          fail("E00", "load", "the C engine does not hold the field " .. q(f) .. " of " .. q(name) .. " yet", nil, nil, FIX)
        end
        types[i] = string.char(ft)
        if f == ty.key then key = i - 1 end
      end
      check(X:model(SLOT[name], table.concat(ty.order, "\0"), table.concat(types), key), "the model " .. q(name), "load")
      for i, f in ipairs(ty.order) do
        local ft = ty.fields[f]
        if ft.t == "enum" then
          check(X:field_enum(SLOT[name], i - 1, table.concat(ft.values, "\0")), "the field " .. q(f) .. " of " .. q(name), "load")
        end
      end
    elseif ty.t == "rowof" then
      check(X:row_of(SLOT[name], SLOT[ty.model]), "the row_of " .. q(name), "load")
    elseif ty.t == "doc" then
      local types = { string.char(TEXT) }
      for i, f in ipairs(DOC_ORDER) do types[i + 1] = string.char(DOC_TYPES[f] or INT) end
      check(X:model(SLOT[name] - 1, "doc\0" .. table.concat(DOC_ORDER, "\0"), table.concat(types), 0), "the document " .. q(name), "load")
      check(X:row_of(SLOT[name], SLOT[name] - 1), "the document " .. q(name), "load")
    end
  end
  for _, name in ipairs(sorted(LABELS)) do
    local t = LABELS[name]
    local keys, words = {}, {}
    for _, k in ipairs(sorted(t)) do keys[#keys + 1] = k; words[#words + 1] = t[k] end
    check(X:labels(name, table.concat(keys, "\0"), table.concat(words, "\0")), "the labels " .. q(name), "load")
  end
  for _, d in ipairs(DERIVES) do
    check(X:derive(SLOT[d.name], d.src, d.kind == "text"), "the derive " .. q(d.name), d.at)
  end
  for _, name in ipairs(ACTION_ORDER) do
    local a = ACTIONS[name]
    local flags, letters = a.hook and A_HOOK or 0, {}
    for _, k in ipairs(a.keys or {}) do
      if k == "role:confirm" then flags = flags | A_ROLE_CONFIRM
      elseif k == "role:back" then flags = flags | A_ROLE_BACK
      elseif k == "role:more" then flags = flags | A_ROLE_MORE      -- the `m` key, a pad's Y (uit_role_keys)
      elseif k == "role:menu" then flags = flags | A_ROLE_MENU      -- a pad's X, the `m` key
      elseif VERB_ROLES[k] then flags = flags | VERB_ROLES[k]
      elseif k:match("^[%l,%.]$") and not k:match("^[qemnwasdlk]$") then letters[#letters + 1] = k; LETTERS[#LETTERS + 1] = string.byte(k) end
    end
    local off = a.off == "hide" and 1 or a.off == "grey" and 2 or 0
    -- its hint, where it names none, its label (the Python layer's Action)
    local hint = a.hint == nil and (a.label or "") or a.hint
    local i = check(X:action(name, a.label or "", hint, a.when, off, flags, table.concat(letters), a.icon or ""),
                    "the action " .. q(name), a.at)
    AIDX[name], ACTS[i] = i, a
    if a.row then check(X:action_row(i, SLOT[a.row]), "the action " .. q(name) .. "'s row", a.at) end
    if a.chars then
      check(X:action_chars(i, a.chars), "the action " .. q(name) .. "'s chars", a.at)
      for c in a.chars:gmatch(".") do LETTERS[#LETTERS + 1] = string.byte(c) end
    end
  end
  for _, w in ipairs(WORKS) do
    DUES[w.name] = check(X:expr(w.due, true), "the work " .. q(w.name) .. "'s due", w.at)
  end
  for _, name in ipairs(PAGE_ORDER) do
    local t = PAGES[name].title
    if t:find("[{}]") and not EXPRS[t] then EXPRS[t] = check(X:expr(t, false), "the page " .. q(name) .. "'s title", PAGES[name].at) end
  end
  local seen, once = {}, {}
  for _, code in ipairs(LETTERS) do
    if not seen[code] then seen[code] = true; once[#once + 1] = code end
  end
  LETTERS = once
end

-- -- state across the line ----------------------------------------------------------

local function cell(ft, v)
  if v == nil then return "" end             -- an optional field's absence: nothing in a template
  if ft == "bool" then return v and "1" or "0" end
  if ft == "number" then
    local s = tostring(v + 0.0)
    return s
  end
  return tostring(v)
end

-- a plain value into slot `s` of type name `t`; nil leaves it absent
local function put(s, t, v)
  if v == nil then X:set_absent(s)
  elseif t == "bool" then X:set_int(s, v and 1 or 0)
  elseif t == "int" then X:set_int(s, v)
  elseif t == "number" then X:set_num(s, v)
  else X:set_text(s, tostring(v)) end
end

local function push(name)
  local s, ty = SLOT[name], DECL[name]
  local v = V[name]
  PUSHED[name] = VER[name] or 0
  local t = ty.t
  if t == "doc" then              -- the store holds the document, which it reads itself
    if DOC_HELD[name] ~= v then
      check(X:set_doc(s, v), "the document " .. q(name), "frame")
      DOC_HELD[name] = v
    end
  elseif t == "model" then
    local out = {}
    for _, r in ipairs(v.rows) do
      for _, f in ipairs(ty.order) do out[#out + 1] = cell(ty.fields[f].t, r[f]) end
    end
    local raw = #out > 0 and table.concat(out, "\0") .. "\0" or ""
    check(X:set_model(s, #v.rows, raw), "the model " .. q(name), "frame")
  elseif t == "record" then
    X:set_int(s, v ~= nil and 1 or 0)
    for _, f in ipairs(ty.order) do put(SLOT[name .. "." .. f], ty.fields[f].t, v and v[f]) end
  elseif v == nil and not ty.opt then put(s, t, "")
  else put(s, t, v) end
end

-- each state whose writes moved since it was pushed, pushed; a derive is the engine's own.
-- Whether any had
local function committed()
  local moved = false
  for name, ty in pairs(DECL) do
    if not ty.derived and PUSHED[name] ~= (VER[name] or 0) then moved = true; push(name) end
  end
  return moved
end

-- a value the engine wrote into slot `s`, into the layer's state
local function pull(s)
  local name, ty = NAMES[s], TYPES[s]
  local v
  if ty.opt and X:absent(s) then v = nil
  elseif ty.t == "bool" then v = X:get_int(s) ~= 0
  elseif ty.t == "int" then v = X:get_int(s)
  elseif ty.t == "rowof" then
    v = X:get_text(s)
    if v == "" then v = nil
    elseif DECL[ty.model].fields[DECL[ty.model].key].t == "int" then v = math.tointeger(tonumber(v)) end
  else v = X:get_text(s) end
  V[name] = v
  touched(name)
  PUSHED[name] = VER[name]
end

-- a row's field the engine wrote (a toggle bound to .field)
local function pull_cell(s, ri, fi)
  local name, ty = NAMES[s], TYPES[s]
  local f = ty.order[fi + 1]
  local ft, raw = ty.fields[f].t, X:get_cell(s, ri, fi)
  local v = raw
  if ft == "bool" then v = raw == "1" elseif ft == "int" then v = math.tointeger(tonumber(raw))
  elseif ft == "number" then v = tonumber(raw) end
  V[name].rows[ri + 1][f] = v
  touched(name)
  PUSHED[name] = VER[name]
end

-- the engine's trace lines, then its events: writes pulled, actions queued
local function drain()
  while true do
    local line = X:trace_next()
    if line == nil then break end
    local kind, name, text = line:match("^(.-)\1(.-)\1(.*)$")
    trace(kind, name, text)
  end
  while true do
    local k, a, m, r, text = X:next()
    if k == nil then break end
    if k == EV_WRITE then pull(a)
    elseif k == EV_DOC then       -- typed into its document: a write, which the store made
      local name = NAMES[a]
      touched(name)
      PUSHED[name] = VER[name]
    elseif k == EV_CELL then pull_cell(a, m, r)
    elseif k == EV_CELLS then     -- an item dropped: the two cells, from and to
      local src, one, two = text:match("^(.-)\2(.-)\2(.*)$")
      fire_placed(ACTS[a].name, src, { one, m + 1 }, { two, r + 1 })
    elseif k == EV_ACTION then
      local act = ACTS[a]
      local src = text:match("^([^\2]*)")
      local tag, arg = text:match("([\3\4])(.*)$")      -- the node's arg=: 0x03 a text, 0x04 an int
      if tag == "\4" then arg = math.tointeger(tonumber(arg)) end
      if arg ~= nil then
        fire_placed(act.name, src, arg)
      elseif m >= 0 and r >= 0 then
        local model = V[NAMES[m]]
        local row = model.rows[r + 1]
        fire_placed(act.name, src, frozen(row, "row " .. q(row[model.key]) .. " of " .. q(model.name), model.ty))
      else
        fire_placed(act.name, src)
      end
    end
  end
end

-- -- the build ----------------------------------------------------------------------

local function lit(v)
  if type(v) == "boolean" then return v and "True" or "False", true end
  if math.type(v) == "integer" then return tostring(v), true end
  return v, false
end

local function c_key(n)
  local k = n.kind
  if k == "page" then return "page" end
  if k == "button" or k == "link" then return n.o.arg ~= nil and n.action .. "/" .. tostring(n.o.arg) or n.action end
  if k == "item" or k == "card" then return n.action end
  if k == "toggle" or k == "slider" or k == "field" or k == "seg" or k == "text_view" or k == "tabs" or k == "cells"
     or k == "text_editor" then return n.a[2] end
  if k == "rows" or k == "table" or k == "cards" or k == "hints" or k == "items" then return n.a[1] end
  if k == "switch" then return "switch:" .. n.a[1] end
  if k == "foot" then return "foot" end
  return n.o.key or n.rkey
end

-- a kind's props in the order the Python layer gives them: `first`, then
-- the props the node was given (by name) but those its head takes (`takes`),
-- then its head's (`last`); a pair whose value is nil is left out
local function pair(k, v) return { k, v } end
local SHAPE = {
  page = { last = function(n) return { pair("title", n.a[1]) } end },
  group = { last = function(n) return { pair("caption", n.a[1]) } end },
  label = { last = function(n) return { pair("text", n.a[1]) } end },
  info = { takes = { "value" }, last = function(n) return { pair("label", n.a[1]), pair("value", n.o.value or "") } end },
  link = { takes = { "value", "arg" }, last = function(n) return { pair("value", n.o.value or "") } end },
  button = { takes = { "kind" }, last = function(n) return { pair("kind", n.o.kind or "normal") } end },
  toggle = { bind = true, takes = { "label" }, last = function(n) return { pair("label", n.a[1]) } end },
  cells = { bind = true },
  slider = { bind = true, takes = { "label", "lo", "hi" },
             last = function(n) return { pair("label", n.a[1]), pair("lo", n.o.lo), pair("hi", n.o.hi) } end },
  field = { bind = true, takes = { "label", "max", "commit", "edit", "keys" },
            last = function(n) return { pair("label", n.a[1]), pair("max", n.o.max or 32), pair("commit", n.o.commit or nil),
                                        pair("edit", n.o.edit ~= "stop" and n.o.edit or nil),
                                        pair("keys", n.o.keys ~= "text" and n.o.keys or nil) } end },
  rows = { model = true },
  bubble = { last = function(n) return { pair("text", n.a[1]) } end },
  empty = { last = function(n) return { pair("title", n.a[1]) } end },
  toast = { last = function(n) return { pair("text", n.a[1]) } end },
  stepper = { last = function(n) return { pair("value", n.a[1]) } end },
  note = { takes = { "lines", "icon" }, last = function(n) return { pair("lines", n.o.lines), pair("icon", n.o.icon or "") } end },
  dialog = { takes = { "buttons" }, last = function(n) return { pair("title", n.a[1]) } end },
  progress = { last = function(n) return { pair("value", n.a[1]) } end },
  seg = { bind = true, takes = { "label", "look", "labels", "text" },
          first = function(n) return { pair("labels", n.o.labels) } end,
          last = function(n) return { pair("label", n.a[1]), pair("look", n.o.look or "seg"), pair("text", n.o.text) } end },
  text_view = { bind = true, first = function(n) return { pair("field", n.field) } end },
  menu = { last = function(n) return { pair("caption", n.a[1]) } end },
  table = { model = true },
  col = { last = function(n) return { pair("text", n.a[1]) } end },
  status = { last = function(n) return { pair("text", n.a[1]) } end },
  split = { takes = { "dir", "sizes" }, last = function(n) return { pair("dir", n.o.dir), pair("sizes", n.o.sizes) } end },
  grid = { takes = { "cols", "rows" }, last = function(n) return { pair("cols", n.o.cols), pair("rows", n.o.rows) } end },
  canvas = { takes = { "draw", "keys" }, last = function(n) return { pair("draw", "draw"), pair("keys", n.o.keys and "keys") } end },
  tabs = { bind = true, takes = { "labels", "offered", "text" },
           last = function(n) return { pair("labels", n.o.labels), pair("text", n.o.text) } end },
  cards = { model = true },
  hints = { model = true },
  items = { model = true },
  panes = { takes = { "dir" }, last = function(n) return { pair("dir", n.o.dir) } end },
  pane = { takes = { "min", "offered" } },
}
-- the kinds that stand only on a placed page: a page that holds one is placed (uit_set_placed)
local PLACED = { panes = true, pane = true, tools = true, text_editor = true }
-- a prop given as a list that is one prop: its values joined, as the Python layer joins a tuple
local JOINED = { sizes = 1, rect = 1 }

local function lower_node(n, parent, path, model, modal)
  local kind = KINDS[n.kind]
  if not kind then fail("E00", n.at, "the C engine does not draw ui." .. n.kind .. " yet", nil, nil, FIX) end
  local key = c_key(n)
  local me = check(X:node(kind, key, parent), "ui." .. n.kind .. " " .. q(key), n.at)
  if n.kind == "panes" or n.kind == "dialog" or n.kind == "popover" then ENDS[me] = n.at end
  local function prop(k, v)
    if v == nil then return end
    if type(v) == "table" and JOINED[k] then
      local parts = {}
      for i, x in ipairs(v) do parts[i] = tostring(x) end
      local rep = {}
      for i, x in ipairs(v) do rep[i] = type(x) == "string" and "'" .. x .. "'" or tostring(x) end
      check(X:prop(me, k, table.concat(parts, " "), "(" .. table.concat(rep, ", ") .. (#v == 1 and ",)" or ")")),
            "ui." .. n.kind .. " " .. k .. "=", n.at)
      return
    end
    if type(v) == "table" then
      for _, line in ipairs(v) do check(X:prop(me, k, tostring(line), nil), "ui." .. n.kind .. " " .. k .. "=" .. q(line), n.at) end
      return
    end
    local src, islit = lit(v)
    local rep = (islit or LIT[k] or (k == "keys" and n.kind == "field")) and (type(v) == "string" and "'" .. v .. "'" or src) or nil
    check(X:prop(me, k, src, rep), "ui." .. n.kind .. " " .. k .. "=" .. q(src), n.at)
  end
  local shape = SHAPE[n.kind] or {}
  if shape.bind then
    check(X:prop(me, "bind", n.a[2], nil), "ui." .. n.kind .. " " .. q(n.a[2]), n.at)
  elseif shape.model then
    check(X:prop(me, "bind", n.a[1], nil), "ui." .. n.kind .. " " .. q(n.a[1]), n.at)
  end
  if shape.first then for _, kv in ipairs(shape.first(n)) do prop(kv[1], kv[2]) end end
  local takes = { key = true }
  for _, k in ipairs(shape.takes or {}) do takes[k] = true end
  for _, k in ipairs(sorted(n.o)) do
    if not takes[k] then prop(k, n.o[k]) end
  end
  if n.o.offered then         -- one prop a value: its condition, the value its literal
    for _, v in ipairs(sorted(n.o.offered)) do
      check(X:prop(me, "offered", n.o.offered[v], v), "ui." .. n.kind .. " offered " .. q(v), n.at)
    end
  end
  if shape.last then
    local h = shape.last(n)
    for i = 1, #h do prop(h[i][1], h[i][2]) end
  end
  if n.kind == "pane" and n.o.min then      -- one prop a pair: "w h", its tab the literal ("" the one pair)
    local m = n.o.min
    if m[1] ~= nil then
      check(X:prop(me, "min", m[1] .. " " .. m[2], ""), "ui.pane min=", n.at)
    else
      for _, v in ipairs(sorted(m)) do check(X:prop(me, "min", m[v][1] .. " " .. m[v][2], v), "ui.pane min " .. q(v), n.at) end
    end
  end
  if n.kind == "pane" then PANE_KEY[me] = key end
  if n.kind == "pane" or n.kind == "panes" then
    local inside = n.up.kind == "pane" or n.up.kind == "panes"
    PANES[me] = { key = key, size = n.o.size, start = n.o.start, grow = n.o.grow,
                  up = n.up.kind == "panes" and parent or nil }
    if inside then
      local kids = PANE_KIDS[parent] or {}
      kids[#kids + 1] = me
      PANE_KIDS[parent] = kids
    end
  end
  if n.kind == "panes" and n.up.kind ~= "pane" and n.up.kind ~= "panes" then
    PANE_ROOTS[#PANE_ROOTS + 1] = { me, n.o.focused, n.o.grown }
  end
  if n.kind == "canvas" then
    DRAWS[me] = n.o.draw
    if n.o.keys then CANVAS_KEYS[key] = { n.o.keys, model, "keys on canvas " .. q(key) } end
    if n.o.pointer then POINTERS[#POINTERS + 1] = { me, key, n.o.pointer, modal, model } end
  end
  if n.action then check(X:node_action(me, AIDX[n.action]), "ui." .. n.kind .. " " .. q(key) .. "'s action", n.at) end
  if n.kind == "dialog" then
    for _, b in ipairs(n.o.buttons) do check(X:node_action(me, AIDX[b]), "ui.dialog's button " .. q(b), n.at) end
  end
  local kids = n.body and n.body.kids or n.kids
  model = shape.model and n.a[1] or model
  modal = modal or n.kind == "popover" or n.kind == "dialog"
  for _, k in ipairs(kids) do lower_node(k, me, path .. "/" .. key, model, modal) end
  if n.cases then              -- rows by=: a case child a value, the row's value picking it
    for _, v in ipairs(DECL[n.a[1]].fields[n.o.by].values) do
      local cm = check(X:node(KINDS.case, "case:" .. v, me), "ui.rows case " .. q(v), n.at)
      for _, k in ipairs(n.cases[v].kids) do lower_node(k, cm, path .. "/" .. v, model, modal) end
    end
  end
  if n.built then
    local rec, f = n.a[1]:match("^(.-)%.(.+)$")
    local ty = rec and DECL[rec] and DECL[rec].t == "record" and DECL[rec].fields[f] or DECL[n.a[1]]
    for _, v in ipairs(ty.t == "enum" and ty.values or { "true", "false" }) do
      local c = n.built[v]
      local cv = v == "true" and "True" or v == "false" and "False" or v
      local cm = check(X:node(KINDS.case, "case:" .. cv, me), "ui.switch case " .. q(v), n.at)
      if c.unit then
        UNITS[#UNITS + 1], UNIT_NAMES[#UNIT_NAMES + 1] = cm, c.unit
        if #UNITS > 31 then fail("E00", n.at, "the C engine does not draw 32 units on one page yet", nil, nil, FIX) end
      end
      for _, k in ipairs(c.kids) do lower_node(k, cm, path .. "/" .. v, model, modal) end
    end
  end
end

local function holds_placed(n)
  if PLACED[n.kind] then return true end
  for _, k in ipairs(n.kids) do if holds_placed(k) then return true end end
  for _, c in pairs(n.built or {}) do if holds_placed(c) then return true end end
  if n.body and holds_placed(n.body) then return true end
  for _, c in pairs(n.cases or {}) do if holds_placed(c) then return true end end
  return false
end

local function lower(p)
  DRAWS, POINTERS, HELD = {}, {}, nil
  CANVAS_KEYS, UNITS, UNIT_NAMES, PANE_KEY, PANE_ROOTS, FOCUS_SEEN = {}, {}, {}, {}, {}, nil
  PANES, PANE_KIDS, FRAMED, ENDS = {}, {}, nil, {}
  X:set_placed(holds_placed(p.root))
  X:build_begin(string.format("%d %s", #stack, p.def.name):sub(1, 31))
  lower_node(p.root, -1, p.def.name)
  local r = X:build_end()
  if r < 0 then check(r, "the page " .. q(p.def.name), ENDS[X:error_node()] or p.def.at) end
end

-- -- the frame -----------------------------------------------------------------------

-- -- pictures: the picture body's sources ----------------------------------------
--
-- The C picture body (native/moy_uitree/moy_uitree.h) asks for a picture the page shows at the size
-- its card draws it: the app's own puts (ui.pictures), and a store drawing through the files the
-- app holds, its folder's kind alone (moy_app_lua.c's files.kind). A cart's cover is the shell's
-- cover cache's, which no Lua app holds.
local function pic_source(pic, w, h)
  local kind, key = pic:match("^(%a+):(.*)$")
  if kind == "own" then
    local p = PICS[key]
    if p == nil then return nil, "no picture " .. q(key) .. " put" end
    if p.data then return "bytes", p.data end
    if p.pixels then return "idx", p.w, p.h, p.pixels end
    local lay = p.render(w, h)
    if lay == nil then return nil, "not drawn at " .. w .. "x" .. h end
    return "rgb", lay, p.clear
  elseif kind == "store" then
    local f = rawget(_G, "files")
    local sk, name = key:match("^([^/]+)/(.+)$")
    if type(f) ~= "table" or f.kind ~= sk or not f.load then return nil, "no file " .. key end
    local blob, err = f.load(name)
    if type(blob) ~= "string" or err then return nil, "no file " .. key end
    return "bytes", blob
  end
  return nil, "no cover"
end

local function made()
  if X then return X end
  X = NEW()
  X:set_app(I.game_clock() and 2 or 1)
  X:run(RUNNING, -1)
  X:pics((rawget(_G, "W") or 320) * (rawget(_G, "H") or 240) * 4, pic_source)
  BACK_PICS.moved = function(text) X:pics_changed(text) end
  X:on_draw(function(node, x, y, w, h, m, ri)
    local f = DRAWS[node]
    if f then
      local ok, err
      local ran = X:run(3, node)            -- a canvas's draw runs: the run rules' R01 and S06
      if m >= 0 and ri >= 0 then             -- a canvas in a rows' body: handed its row
        local model = V[NAMES[m]]
        local row = model.rows[ri + 1]
        ok, err = pcall(f, x, y, w, h, frozen(row, "row " .. q(row[model.key]) .. " of " .. q(model.name), model.ty))
      else
        ok, err = pcall(f, x, y, w, h)
      end
      X:run(ran, -1)
      if not ok then error(err, 0) end
    end
  end)
  declare()
  for name, ty in pairs(DECL) do if not ty.derived then push(name) end end
  local k = I.SKIN
  if k.key and X.skin then X:skin(k.panel, k.button, k.focus, k.item, k.key, k.ink, k.dim, k.focus_ink, k.ground) end
  X:open()
  return X
end

-- what the engine computes, over the state the handlers wrote so far (pushed first)
local function now()
  made()
  committed()
  return X
end

I.BACK.declare = made

-- what runs entered (uit_run): the store keeps it once made, and answers the run rules by it
I.BACK.runs = function(what)
  local was = RUNNING
  RUNNING = what
  if X then X:run(what, -1) end
  return was
end

-- op on `k` (a state's name, or a command's) now: nil, or the run rule's refusal (the code and
-- message); with no store yet, the rules alone over what runs
I.BACK.gate = function(op, k)
  local r
  if not X then
    if not RUN then return end
    return RUN(RUNNING, op, op == 0 and DECL[k] and DECL[k].derived and 1 or 0, k)
  elseif op <= 1 then
    local s = SLOT[k]
    if not s then return end
    r = op == 0 and X:write(s) or X:read(s)
  else
    r = X:command(op, k)
  end
  if r >= 0 then return end
  return X:error_code(), X:error(), "", "", X:error_fix()
end

-- page p lowered into the store, never drawn: the engine's dump of it
I.BACK.check = function(p)
  made()
  lower(p)
  LOWERED = nil
  return X:dump()
end

I.BACK.derived = function(name)
  local x = now()
  x:derive_settle()
  if DECL[name].t == "bool" then return x:get_int(SLOT[name]) ~= 0 end
  return x:get_text(SLOT[name])
end

I.BACK.holds = function(name) return now():action_holds(AIDX[name]) end

I.BACK.due = function(name) return now():expr_holds(DUES[name]) end

-- a page's title now (a template's text, rendered by the engine)
I.BACK.text = function(src)
  if not src:find("[{}]") then return src end
  local x = now()
  return x:expr_text(EXPRS[src])
end

-- The host's back (the bar's chevron, Esc, B), which the frame before offered
-- (F_BACK): a shown dialog's first button, a shown popover's close=, the page
-- under this one, else the app's back role
local function back()
  if X:dialog() >= 0 then
    local a, key = X:back_dialog()
    if a >= 0 then fire(ACTS[a].name, "back on dialog " .. q(key)) end
    return
  end
  local a, key = X:back_popover()
  if a ~= -2 then
    if a >= 0 then fire(ACTS[a].name, "back on popover " .. q(key)) end
    return
  end
  if #stack > 1 then fire_fn(T.pop, "back", "the bar's back") return end
  local name = KEYMAP["role:back"]
  if name and X:can(AIDX[name], -1) then fire(name, "role back") end
end

-- Where the last frame drew canvas KEY in the row of list MODEL (a rows list's
-- body or a table's) under (tx, ty): its corner and the row, read-only; nil
-- outside the list's view and its rows
local function list_point(model, key, tx, ty)
  local vx, vy, vw, vh = X:rect(model)
  if vx and not (tx >= vx and tx < vx + vw and ty >= vy and ty < vy + vh) then return nil end
  local m = V[model]
  for _, row in ipairs(m.rows) do
    local x, y = X:hit(tostring(row[m.key]) .. "/" .. key, tx, ty)
    if x then
      return x, y, frozen(row, "row " .. q(row[m.key]) .. " of " .. q(m.name), m.ty)
    end
  end
end

-- A canvas with pointer= is handed down, drag and up in its own coordinates,
-- at the rect the last frame drew it at; the press that starts on it holds it
-- until release; while a popover or a dialog is up, only a canvas in it takes
-- a press (uitree_c.py's CEditorPage.point)
local function pointers()
  if #POINTERS == 0 and not HELD then return end
  local tx, ty, tapped, held = touch()
  local h = HELD
  if h then
    if tx ~= nil and held then
      if tx ~= h.px or ty ~= h.py then
        h.px, h.py = tx, ty
        fire_placed(h.name, "pointer drag on canvas " .. q(h.key), event("drag", tx - h.x, ty - h.y, "touch", h.row))
      end
      return
    end
    HELD = nil
    fire_placed(h.name, "pointer up on canvas " .. q(h.key), event("up", (tx or h.px) - h.x, (ty or h.py) - h.y, "touch", h.row))
    return
  end
  if not tapped then return end
  local up = X:dialog() >= 0 or X:popover() ~= nil
  for _, p in ipairs(POINTERS) do
    local x, y, row
    if p[5] then
      x, y, row = list_point(p[5], p[2], tx, ty)
    else
      x, y = X:hit(p[2], tx, ty)
    end
    if x and (p[4] or not up) then
      local key, name = p[2], p[3]
      fire_placed(name, "pointer down on canvas " .. q(key), event("down", tx - x, ty - y, "touch", row))
      if held then HELD = { key = key, name = name, x = x, y = y, px = tx, py = ty, row = row }
      else fire_placed(name, "pointer up on canvas " .. q(key), event("up", tx - x, ty - y, "touch", row)) end
      return
    end
  end
end

-- a letter an action declares, pressed where the engine gives it to that
-- action (uit_letter: not into a focused field), and the confirm role's key
-- where nothing is focused, as uitree_c.py's keys() fires them
-- The one action answering key `k` whose unit shows (uitree_c.py's _chord): two units'
-- actions may share a key, and two of them shown together are U08
local function live_on(k)
  local hit
  for _, o in ipairs(KEYS_ON[k] or {}) do
    local b = ACTIONS[o.name]
    if live(b) then
      if hit then
        fail("U08", b.at, q(hit.name) .. " and " .. q(b.name) .. " answer one key while both are shown", "one shown unit on "
             .. q(k), "two", "never show two units that answer one key together")
      end
      hit = b
    end
  end
  return hit
end

local function letters()
  for _, code in ipairs(LETTERS) do
    if keyp(code) then
      local a = X:letter(code)
      if a >= 0 then
        local c = string.char(code)
        local x = ACTS[a]
        if KEYS_ON[c] then              -- the C engine's pick knows no units: the shown unit's action
          local hit = live_on(c)
          x = hit and (hit == x or X:can(AIDX[hit.name], -1)) and hit or nil
        elseif not live(x) then
          x = nil
        end
        if x and x.takes == "char" then fire_placed(x.name, "key " .. q(c), c)
        elseif x then fire_placed(x.name, "key " .. q(c)) end
      end
    end
  end
  if KEYMAP["role:confirm"] and (btnp("a") or keyp(13)) and X:unfocused() and X:dialog() < 0 then
    local hit = live_on("role:confirm")
    if hit then fire_placed(hit.name, "role confirm") end
  end
end

-- The units the frame showed (uit_live), the layer's R.live, once a page has bound one
local function live_units()
  if #UNITS == 0 and R.live == nil then return end
  local mask = check(X:live(UNITS), "the units shown", "frame")
  local on = {}
  for i, u in ipairs(UNIT_NAMES) do
    if (mask >> (i - 1)) & 1 == 1 then on[u] = true end
  end
  R.live = on
end

-- The keys to the focused canvas's keys= (handed its row in a list's body, as
-- its draw is), run as a handler: where it answers true it took them, and the
-- page's frame and the actions' letters see none (uitree_c.py's _canvas_took)
local function canvas_keys()
  local f = R.focused
  if not f or f == "" or not next(CANVAS_KEYS) then return false end
  local got, rk = CANVAS_KEYS[f], nil
  if not got then
    local k
    rk, k = f:match("^(.*)/([^/]*)$")
    got = k and CANVAS_KEYS[k]
  end
  if not got then return false end
  local fn, model, label, took = got[1], got[2], got[3], nil
  if model then
    local m = V[model]
    for _, row in ipairs(m.rows) do
      if tostring(row[m.key]) == rk then
        took = I.as_handler(label, fn, frozen(row, "row " .. q(rk) .. " of " .. q(m.name), m.ty))
      end
    end
  else
    took = I.as_handler(label, fn)
  end
  if took ~= true then return false end
  X:keys_taken()
  return true
end

-- -- the panes a page's own frame draws ---------------------------------------------------
--
-- The engine lays them out, draws their dividers inline and writes the held sizes a let-go
-- leaves (queued writes, pulled as any control's). The back end keeps the pane the keys reach:
-- a press in a pane gives it them, focus moved into one follows, and the outermost panes'
-- focused= state holds its key (uitree_c.py's CEditorEngine._workspace).

-- the outermost panes the page shows, else nil
local function panes_shown()
  for _, r in ipairs(PANE_ROOTS) do
    if X:pane_ask(r[1], 0, 0) == 1 then return r end
  end
end

-- the panes the last pass drew, in reading order: { key, x, y, w, h } each
local function pane_order()
  local w = X:panes()
  local out = {}
  if #w < 8 then return out end
  local at = 9 + w[5] * 10 + w[6] * 11
  for _ = 1, w[7] do
    out[#out + 1] = { PANE_KEY[w[at]], w[at + 1], w[at + 2], w[at + 3], w[at + 4] }
    at = at + 10
  end
  return out
end

local function pane_at(order, x, y)
  if x == nil then return nil end
  for _, p in ipairs(order) do
    if x >= p[2] and x < p[2] + p[4] and y >= p[3] and y < p[3] + p[5] then return p[1] end
  end
end

-- before the frame: a press in a pane gives it the keys
local function panes_point(root)
  local tx, ty, tapped = touch()
  if tapped and X:dialog() < 0 and X:popover() == nil then
    local k = pane_at(pane_order(), tx, ty)
    if k then PANE_CUR = k end
  end
  X:panes_set(1, PANE_CUR, false, FRAMES * 1000 // 30)     -- the run's frame sets the unit and the pointer
end

-- the shown panes under panes `node`, in reading order: their nodes (uitree_editor.py's _panes_in)
local function panes_in(node, out)
  out = out or {}
  for _, k in ipairs(PANE_KIDS[node] or {}) do
    if X:pane_ask(k, 0, 0) == 1 then
      if PANE_KEY[k] then out[#out + 1] = k else panes_in(k, out) end
    end
  end
  return out
end

-- state `nm` written by the workspace, traced as uitree_c.py's _write and _hold trace it (each
-- value's Python repr)
local function repr(v)
  if v == nil then return "None" end
  return type(v) == "string" and q(v) or tostring(v)
end

local function ws_write(nm, v, why)
  local old = V[nm]
  V[nm] = v
  touched(nm)
  trace("state", nm, repr(old) .. " -> " .. repr(v) .. "   (" .. why .. ")")
end

-- after the frame: the pane the keys reach follows focus, else stays, else is the first; the
-- outermost panes' focused= state written with its key
local function workspace(root)
  local order = pane_order()
  local fk = X:focused()
  if fk ~= FOCUS_SEEN then
    FOCUS_SEEN = fk
    local x, y = nil, nil
    if fk and fk ~= "" then x, y = X:rect(fk) end
    PANE_CUR = pane_at(order, x, y) or PANE_CUR
  end
  local shown = panes_in(root[1])
  local named = false
  for _, k in ipairs(shown) do if PANE_KEY[k] == PANE_CUR then named = true end end
  if not named then PANE_CUR = shown[1] and PANE_KEY[shown[1]] or nil end
  local nm = root[2]
  if nm and V[nm] ~= PANE_CUR then ws_write(nm, PANE_CUR, "pane focus") end
end

-- -- the workspace's keys (uitree_c.py's CEditorEngine._pane_keys) --------------------------

local KEY_STEP = 8              -- desk units a Ctrl+Alt+arrow moves a divider (uitree_editor.py's)
local PQ_MIN, PQ_UNIT = 1, 4    -- uit_pane_ask's

-- the keys to pane `key`: its first stop takes focus (uitree_c.py's focus_pane)
local function focus_pane(key)
  PANE_CUR = key
  local order, i = pane_order(), 0
  while true do
    local id = X:stop(i)
    if id == nil then break end
    local x, y = X:rect(id)
    if pane_at(order, x, y) == key then
      X:want_focus(id)
      break
    end
    i = i + 1
  end
  return true
end

-- a child's held size now, in pixels: its state, else its start (desk units); nil grows
local function size_of(k, du)
  local p = PANES[k]
  if p.grow or not p.size then return nil end
  local v = V[p.size]
  if v ~= nil then return v end
  local st = p.start
  return (type(st) == "string" and (V[st] or 0) or st or 0) * du
end

-- the held sizes of children `js` of `kids` written from `sizes`; the child that grows holds none
local function hold(kids, sizes, js, du, why)
  for _, j in ipairs(js) do
    local p = PANES[kids[j]]
    if p.size and not p.grow and not (size_of(kids[j], du) == sizes[j] and V[p.size] ~= nil) then
      ws_write(p.size, sizes[j], why)
    end
  end
end

-- every divider under panes `node` back where its panes start (Ctrl+0)
local function reset_sizes(node)
  for _, k in ipairs(PANE_KIDS[node] or {}) do
    local p = PANES[k]
    if p.size and not p.grow and V[p.size] ~= nil then ws_write(p.size, nil, "Ctrl+0") end
    reset_sizes(k)
  end
end

-- the last pass's splits: { node, axis, kids, sizes } each
local function splits()
  local w = X:panes()
  local out = {}
  if #w < 8 then return out end
  local at = 9 + w[5] * 10 + w[6] * 11 + w[7] * 10
  for _ = 1, w[8] do
    local sp = { node = w[at], axis = w[at + 2], kids = {}, sizes = {} }
    local nk = w[at + 1]
    at = at + 13
    for j = 1, nk do
      sp.kids[j], sp.sizes[j] = w[at], w[at + 1]
      at = at + 4
    end
    out[#out + 1] = sp
  end
  return out
end

-- Ctrl+Alt+arrows: the pane the keys reach moves its right (left and right) or bottom (up and
-- down) divider KEY_STEP units, neither pane beside it under its minimum (uitree_editor.py's nudge)
local function nudge(root, code)
  local axis = (code == T.LEFT or code == T.RIGHT) and 0 or 1
  local du = X:pane_ask(root[1], PQ_UNIT, 0)
  local step = KEY_STEP * du * ((code == T.LEFT or code == T.UP) and -1 or 1)
  local p
  for _, k in ipairs(panes_in(root[1])) do if PANE_KEY[k] == PANE_CUR then p = k end end
  local all = splits()
  while p ~= nil and PANES[p].up ~= nil do
    local par = PANES[p].up
    for _, sp in ipairs(all) do
      local kids, sizes = sp.kids, sp.sizes
      local i
      for j = 1, #kids - 1 do if kids[j] == p then i = j end end
      if sp.node == par and sp.axis == axis and i then
        local lo = X:pane_ask(kids[i], PQ_MIN, axis)
        local pair = sizes[i] + sizes[i + 1]
        local hi = math.max(lo, pair - X:pane_ask(kids[i + 1], PQ_MIN, axis))
        local got = { table.unpack(sizes) }
        got[i] = math.min(hi, math.max(lo, sizes[i] + step))
        got[i + 1] = pair - got[i]
        hold(kids, got, { i, i + 1 }, du, "Ctrl+Alt+arrow on " .. q(PANE_CUR))
        return true
      end
    end
    p = par
  end
  return true
end

-- F6 and Shift+F6 step the pane the keys reach, Ctrl+Shift+Enter grows it or puts it back,
-- Ctrl+0 puts every divider back, Ctrl+Alt+arrows move its right or bottom divider: true where
-- one acted, its keys then taken from the page (ui.key: the frame's key event at its press)
local function pane_keys()
  local root = FRAMED
  if root == nil then return false end
  local code, mods, press = T.key()
  if not press then return false end
  local ctrl = mods & T.CTRL ~= 0
  local took = false
  if code == T.F1 + 5 and not ctrl then
    local order = panes_in(root[1])
    if #order == 0 then return false end
    local j = 1
    for i, k in ipairs(order) do if PANE_KEY[k] == PANE_CUR then j = i end end
    j = (j - 1 + (mods & T.SHIFT ~= 0 and -1 or 1)) % #order + 1
    took = focus_pane(PANE_KEY[order[j]])
  elseif ctrl and mods & T.SHIFT ~= 0 and (code == 10 or code == 13) and root[3] then
    ws_write(root[3], V[root[3]] ~= PANE_CUR and PANE_CUR or nil, "Ctrl+Shift+Enter")
    took = true
  elseif ctrl and mods & (T.ALT | T.SHIFT) == 0 and code == 48 then
    reset_sizes(root[1])
    took = true
  elseif ctrl and mods & T.ALT ~= 0 and code >= T.LEFT and code <= T.DOWN then
    took = nudge(root, code)
  end
  if took then X:keys_taken() end
  return took
end

-- The host's back while the panes the last frame showed hold a pane grown (the engine offers
-- the way back then): the pane put back, unless a popover shows (uitree_c.py's _back)
local function back_grown()
  local nm = FRAMED and FRAMED[3]
  if nm == nil or V[nm] == nil or X:back_popover() ~= -2 then return false end
  ws_write(nm, nil, "back")
  return true
end

-- -- the pages beside one another: each keeps its tree (uit_aside) while slides alone lead from one to
-- the next, so what a peek built is what the slide lands on. Any other way to a page builds it anew.
local ASIDE = {}                -- a place of the store's -> the page set aside there: { p, its front's tables }
local PLACES = 2                -- (UIT_ASIDES)
local AGE = 60000               -- a page beside is built anew for a peek once its tree is this old (ms)
local SOON = 700                -- a page landed on with a tree older than this is built again to compare, this long after
local LANDED = nil              -- the page landed on, until that

local function clock() return type(time) == "function" and time() or 0 end

local function tables()
  return { DRAWS, POINTERS, CANVAS_KEYS, UNITS, UNIT_NAMES, PANE_KEY, PANE_ROOTS, PANES, PANE_KIDS, ENDS }
end

-- the store's page exchanged with place `k`'s; false where there is no room
local function exchange(k)
  local rec = { p = LOWERED, t = tables() }
  if X:aside(k) < 0 then return false end
  local got = ASIDE[k] or { t = { {}, {}, {}, {}, {}, {}, {}, {}, {}, {} } }
  ASIDE[k] = rec
  DRAWS, POINTERS, CANVAS_KEYS, UNITS, UNIT_NAMES, PANE_KEY, PANE_ROOTS, PANES, PANE_KIDS, ENDS = table.unpack(got.t)
  LOWERED, HELD, FOCUS_SEEN, FRAMED = got.p, nil, nil, nil
  return true
end

-- none of the pages set aside holds (their places stay the store's, for the next)
local function forget()
  for _, rec in pairs(ASIDE) do rec.p = nil end
  LANDED = nil
end

-- where the page of `def` is set aside, true; else where the next page goes: a place that holds
-- none, or one of a page not beside `def`
local function place_of(def)
  local free, far
  for k = 0, PLACES - 1 do
    local held = ASIDE[k] and ASIDE[k].p
    if not held then free = k
    elseif held.def == def then return k, true
    elseif not def.beside or def.beside[1] ~= held.def.name and def.beside[2] ~= held.def.name then far = k end
  end
  return free or far or 0, false
end

-- page `p` in the store, built and lowered where another was; `step`, one of the two; `keep`, the
-- other set aside. A page whose tree is set aside takes neither. Whether it stands
local function lowered(p, step, keep)
  made()
  if p.root and stale(p) then
    trace("build", p.def.name, "again")
    p.root = nil
    if LOWERED == p then p.refocus, LOWERED = R.focused, nil end
  end
  if LOWERED == p then return true end
  local k, there = place_of(p.def)
  if there and stale(ASIDE[k].p) then ASIDE[k].p, there = nil, false end
  if there and (ASIDE[k].p == p or not p.root) and exchange(k) then
    p.root, p.built, LOWERED = LOWERED.root, LOWERED.built, p
  else
    if not p.root then
      build_page(p)
      p.built = clock()
      if step then return false end
    end
    if keep and LOWERED and LOWERED.def.beside then exchange(k) end
    lower(p)
    LOWERED = p
  end
  if p.refocus then X:want_focus(p.refocus); p.refocus = nil end
  return true
end

-- whether two builds made the same tree (a function, a canvas's draw or a pointer's, is its own build's)
local function same(a, b)
  if a == b then return true end
  if type(a) ~= "table" or type(b) ~= "table" then return false end
  for k, v in pairs(a) do
    if k ~= "up" and k ~= "at" and not same(v, b[k]) then return false end
  end
  for k in pairs(b) do if a[k] == nil then return false end end
  return true
end

-- the drawings that show move on, LIVES ms apart at the least: not under a finger or a slide or till
-- the finger has been up SOON ms, nor where the screen is dark
local LIVES, TICK, LIVE = 30, 16, { at = 0, rest = 0 }
local function live(ahead)              -- `ahead`: how long till the frame that would draw them
  local now, _, _, _, held = clock(), touch()
  if held or X:slides() ~= 0 then LIVE.rest = now end
  local went = now - LIVE.at
  if went + ahead < LIVES or now - LIVE.rest < SOON then return end
  LIVE.at = now
  if moybyte and moybyte.lit and moybyte.lit() == 0 then return end
  if X:pics_alive(math.min(100, went // 1)) then X:moved() end
end

-- a tick: the page landed on whose tree was built a while before is built again once the finger has been
-- up SOON ms, and takes the new one where what it is built from moved meanwhile
I.BACK.tick = function(p)
  if LOWERED == p then live(0) end
  local l = LANDED
  if not l then return end
  if l.p ~= p or LOWERED ~= p then LANDED = nil return end
  local _, _, _, held = touch()
  if held or X:slides() ~= 0 then l.at = clock() return end
  if clock() - l.at < SOON then return end
  LANDED = nil
  local new = { def = p.def }
  build_page(new)
  p.built = clock()
  if same(p.root, new.root) then return end
  p.root = new.root
  p.refocus = R.focused
  lower(p)
  if p.refocus then X:want_focus(p.refocus); p.refocus = nil end
  X:moved()
end

-- a handler's ui.focus, before the frame it moves focus in
local function asked()
  local fa = R.focus_asked                   -- the last frame judged an app's ui.focus
  if fa then
    R.focus_asked = nil
    check(X:focus_missed(), "ui.focus(" .. q(fa.key) .. ")", fa.at)
  end
  local pf = R.pending_focus
  if pf then
    R.pending_focus = nil
    check(X:want_focus(pf.key), "ui.focus(" .. q(pf.key) .. ")", pf.at)
    R.focus_asked = pf
  end
end

-- a frame's end, `r` its answer: its units shown, its events, its focus
local function framed(r)
  if r == E_CHECK then check(r, "the page " .. q(LOWERED.def.name), LOWERED.def.at) end
  if r < 0 then fail("X01", "frame", "the C engine's frame found no run open", "a run", "none") end
  live_units()
  drain()
end
local function focused()
  R.focused = X:focused()
  I.SYS.focus = R.focused or ""
end

-- where the page's slide to the one beside it stands (uit_slides), by the finger or because
-- `p`, which the app shows now, is its neighbour: 0 none, 1 under way, SLIDES_IN landed, `p`
-- then made under the picture that stands, a step a frame
local SLIDES_IN, SLIDES_LEFT = 2, 3
local function sliding(p)
  return LOWERED ~= nil and X:slides(p ~= LOWERED and p.def.name or nil) or 0
end

-- the page at side `s` of `p` (1 the left) drawn in its place, for the console to copy: no handler of
-- it runs, its shown= neither, and p's own frame comes after, its focus where it was
local PEEKED
local SLID = nil                -- the page the last slide led to
local function peek(p, s)
  local name = p.def.beside and p.def.beside[s]
  if not PAGES[name] then return false end
  if not PEEKED or PEEKED.def.name ~= name then
    local k, there = place_of(PAGES[name])
    if there and clock() - ASIDE[k].p.built >= AGE then ASIDE[k].p, there = nil, false end
    PEEKED = there and ASIDE[k].p or { def = PAGES[name] }
  end
  local first = LOWERED ~= PEEKED
  if first then p.refocus = R.focused end
  lowered(PEEKED, false, true)
  for _ = 1, first and 0 or 4 do    -- several owed pictures, in a frame that builds no page
    if X:pics_owed() then X:pics_step() end
  end
  framed(X:frame(F_BAND | F_PEEK | math.min(255, #stack) * F_PAGES))
  return true
end

I.BACK.frame = function(p)
  local s = sliding(p)
  if s >= SLIDES_LEFT then
    committed()
    if peek(p, s - SLIDES_LEFT + 1) then return end
    s = 0
  end
  PEEKED = nil
  if s ~= 0 then
    SLID = p
  elseif p ~= SLID and p ~= LOWERED then
    local k = place_of(p.def)
    if not ASIDE[k] or ASIDE[k].p ~= p then forget() end      -- (not back from a peek)
  end
  if s == SLIDES_IN and lowered(p, true, true) then
    X:landed()                      -- its tree stood ready: it draws in this frame
    if clock() - p.built > SOON then LANDED = { p = p, at = clock() } end
    s = 0
  end
  if s ~= 0 then                    -- the page's picture is under way: its keys are the app's still
    letters()
    if X:backed() and not back_grown() then back() end
    return framed(X:frame(F_BAND | F_TRACE | F_BACK | math.min(255, #stack) * F_PAGES))
  end
  lowered(p, false, SLID == p)
  local took = pane_keys() or canvas_keys()
  committed()
  pointers()
  if not took then letters() end
  asked()
  if X:backed() and not back_grown() then back() end
  FRAMES = FRAMES + 1
  local root = #PANE_ROOTS > 0 and panes_shown() or nil
  if root then panes_point(root) end
  if X:pics_owed() then X:pics_step() end    -- one owed picture a frame, before it paints
  framed(X:frame(F_BAND | F_TRACE | F_BACK | math.min(255, #stack) * F_PAGES))
  if root then workspace(root) end
  FRAMED = root
  focused()
  live(TICK)                        -- the next is due at once where this one took its time
end

-- the page's next frame shows what its last did not, a picture still to come among it
I.BACK.moved = function() if X then X:moved() end end

-- -- a game's pages (uitree_game.lua) ------------------------------------------------

local PAINTED = nil             -- the page a running game's layer holds

-- whether page `p` pauses the game
I.BACK.pausing = function(p)
  lowered(p)
  return X:pausing()
end

-- one pass of page `p` with the presses `btnp`, `from` this console (0), a match's player (1) or
-- nobody (2): one that pauses the game each time, one over a running game where a
-- state it shows moved. Whether another pass shows what this one's input did
I.BACK.page = function(p, btnp, from)
  lowered(p)
  local pauses, moved = X:pausing(), committed()
  if not pauses and not moved and PAINTED == p and not X:pics_owed() then return end
  if pauses and from == 0 then
    if not canvas_keys() then letters() end
    pointers()
    committed()
  end
  asked()
  FRAMES = FRAMES + 1
  if X:pics_owed() then X:pics_step() end
  local r = X:page(btnp, from)
  framed(r)
  PAINTED = p
  if r > 0 and r & LEFT ~= 0 then           -- B: a dialog's first button, else the page closes
    if X:dialog() >= 0 then back() else fire_fn(T.pop, "back", "B") end
  end
  focused()
  return r > 0 and r & OWES ~= 0
end

I.BACK.keep = function()
  for i = 1, #stack - 1 do                  -- a running page under this one still shows
    if stack[i] == PAINTED then X:over() end
  end
  check(X:keep(), "the game's frame under a page", "frame")
end
I.BACK.place = function() made(); return X:place() end
I.BACK.over = function() X:over() end
-- (neither reads the state, whose changes are the next page's to see)
I.BACK.seats = function() made(); return X:seats() end
I.BACK.step = function(run) made(); X:step(run) end
I.BACK.tell = function(ticks, front)
  now():tell(ticks, front)
end

-- the store's tree as text (the dump's grammar, uitree.py's): the page the last frame drew
function T._dump() return X and X:dump() or "" end
