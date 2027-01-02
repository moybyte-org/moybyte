-- The three places: how large what stands on them is, Home of its parts (tree.lua, parts.lua), and the
-- ways from one to another.

LEAN = 8                      -- over and under the words of an open part
BAR, STRIP = 40, 40             -- the bar at the head, 80 pixels for a finger at text size 2
GAP = 8
PAD, KEY, ROW = 8, 40, 36             -- a card's margin, a finger's key and row
NAV, EDGE, KEYS = 40, 8, 0                   -- the bar with its air, the page's own margin, and round keys on no card

FS = 1                              -- the glass's pixels a pixel at 1x, the text size
DESK = false                        -- a desk's window or glass; a build can't ask, so `dress` does
STEP = 1                            -- how much larger everything is there
WORDY = false                       -- a list has room for more than its figures
LARGE = false                       -- a ten-inch panel's glass, read from standing
PLACE_W, PLACE_H = 320, 240               -- the room of the place built last, in pixels at 1x
-- The room of the page under build (`place`: one of the three). A wall's screen has room round its
-- parts, a small one none to give.
function room(place)
    local w, h = ui.room()
    FS = select(3, content_rect()) // w
    local desk, much = DESK, math.min(w, h) >= 340
    LARGE = not desk and math.min(w, h) >= 350
    GAP, PAD = much and 12 or 8, much and 16 or 8
    BAR, KEY, ROW, STRIP = desk and 56 or 40, desk and 72 or 40, desk and 70 or 36, desk and 72 or much and 48 or 40
    OPEN = much and 10 or 8           -- so that its words stand over the plates' edge
    EDGE, GAP, PAD = much and (LOOK.edge or 20) or GAP, much and LOOK.gap or GAP, much and (LOOK.pad or 6) or PAD
    KEYS = much and LOOK.keys or 0
    NAV = BAR + (much and 10 or 0)
    STEP, UPRIGHT = desk and 2 or 1, h > w
    WORDY = (h > w and w or w // 2) >= 290    -- what House's lists have across
    EDGE, GAP, PAD, OPEN, KEYS, LEAN = EDGE * STEP, GAP * STEP, PAD * STEP, OPEN * STEP, KEYS * STEP, 8 * STEP
    if place then PLACE_W, PLACE_H = w, h end
    return w, h
end
-- What gap= and pad= take for `px` pixels at 1x: on a desk the toolkit makes two of each. (A small
-- glass under a finger has twice the air besides, and wants it.)
function air(px) return -(-px // STEP) end

-- The least a part's cell is, in pixels at 1x.
function least_of(id)
    local part = PARTS[id]
    local least = type(part.least) == "function" and part.least(have) or part.least
    local round = part.open and OPEN or part.card and PAD or part.cards and 0 or KEYS
    local key = not (part.open or part.card or part.cards)
    return least[1] + 2 * round, (key and KEY * 4 // 5 or least[2]) + 2 * (part.open and LEAN or round)
end

function way() return PLACE_H > PLACE_W and "up" or "side" end

-- Home's tree in w x h: what this home has something for, and as many parts, in reading order, as
-- have room; what is over, House shows.
local function first_tree()
    local tree, own = tree_copy(FIRST[way()]), LOOK.shares or {}       -- a theme's own shares of its height
    for i = 3, #tree do tree[2][i - 2] = own[tree[i]] or tree[2][i - 2] end
    return tree
end
function home_tree(w, h)
    local tree = tree_map(TREES[way()] or first_tree(), function(id) return PARTS[id] and PARTS[id].fits(have) and id or nil end)
    local over = {}
    while tree do
        local ids = tree_ids(tree)
        local lw, lh = tree_least(tree, least_of, GAP)
        if #ids == 1 or lw <= w and lh <= h then break end
        table.insert(over, 1, ids[#ids])
        tree = tree_remove(tree, ids[#ids])
    end
    return tree, over
end

function home_room() return PLACE_W - 2 * EDGE, PLACE_H - NAV - EDGE end

local function house_parts()
    local out, seen = {}, {}
    local _, over = home_tree(home_room())
    for _, list in ipairs({ HOUSE, over }) do
        for _, id in ipairs(list) do
            if PARTS[id].fits(have) and not seen[id] then seen[id], out[#out + 1] = true, id end
        end
    end
    return out
end

-- Part `id` in its cell, w x h pixels at 1x.
function part_cell(id, w, h)
    local part = PARTS[id]
    if part.cards then
        part.build(w, h, have)
    elseif part.open then
        ui.group("", { look = "open", size = "large", pad = air(LEAN) }, function()
            ui.split({ dir = "row", sizes = { math.max(0, OPEN - LEAN), "1*" }, gap = 0, pad = 0 }, function()
                ui.label("")
                ui.group("", { align = part.high and have.scene and "start" or "center" }, function()
                    part.build(w - 2 * OPEN, h - 2 * LEAN, have)
                end)
            end)
        end)
    else
        local p = part.card and PAD or KEYS
        ui.group("", { look = part.card and "card" or nil, size = "large", pad = air(p), align = "center" }, function()
            part.build(w - 2 * p, h - 2 * p, have)
        end)
    end
end

-- House: what plays and what else is no list keeps its place, in reach, and the
-- lists scroll as one page, each shown to its last row: under it, or on a wide
-- screen beside it. Where they would take the lists' room, those that a list's
-- row can say (`row`) are a last list there.
function house(w, h)
    local stay, lists = {}, {}
    for _, id in ipairs(house_parts()) do
        local to = PARTS[id].list and lists or stay
        to[#to + 1] = id
    end
    if #stay + #lists == 0 then
        return ui.empty("Nothing here yet", { icon = "home", lines = { "Your speakers and the next days stand here." } })
    end
    local wide = #lists > 0 and w >= 460 and w > h
    local cw = (wide and (w - GAP) // 2 or w) - GAP
    local high, more = 0, {}
    for _, id in ipairs(stay) do
        local _, least = least_of(id)
        high = high + least + GAP
    end
    if #lists > 0 and high > (wide and h or h * 3 // 5) then
        local kept = {}
        for _, id in ipairs(stay) do
            local to = PARTS[id].row and more or kept
            to[#to + 1] = id
        end
        stay = kept
    end
    local function page()
        ui.scroll("lists", function()
            for i, id in ipairs(lists) do
                if i > 1 then ui.row("air" .. i, { pad = air(4) }, function() ui.label("", { face = "caption" }) end) end
                ui.group("", { size = "large", pad = air(4) }, function() ui.label(PARTS[id].name, { face = "caption", caps = true, tone = "dim" }) end)
                ui.group("", { look = "card", size = "large" }, function() PARTS[id].build(cw, h, have) end)
            end
            if #more == 0 then return end
            ui.row("air0", { pad = air(4) }, function() ui.label("", { face = "caption" }) end)
            ui.group("", { look = "card", size = "large" }, function() for _, id in ipairs(more) do PARTS[id].row() end end)
        end)
    end
    if #stay == 0 then return page() end
    local room = ((wide or #lists == 0) and h or h * 3 // 5) // #stay - GAP
    local sizes = {}
    for i, id in ipairs(stay) do
        local _, least = least_of(id)
        sizes[i] = (wide or #lists == 0) and "1*" or math.min(math.max(least, (PARTS[id].tall or 130) + 3 * (KEY - 40)), room)
    end
    if not wide and #lists > 0 then sizes[#sizes + 1] = "1*" end
    local function kept()
        for i, id in ipairs(stay) do part_cell(id, cw, sizes[i] == "1*" and room or sizes[i]) end
    end
    if not wide then
        return ui.split({ dir = "col", sizes = sizes, gap = air(GAP), pad = air(1) }, function()
            kept()
            if #lists > 0 then page() end
        end)
    end
    ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = air(GAP), pad = air(1) }, function()
        ui.split({ dir = "col", sizes = sizes, gap = air(GAP), pad = 0 }, kept)
        page()
    end)
end

-- A row of large buttons, or `rows` of them.
function keys(cols, body, rows)
    ui.group("", { size = "large" }, function()
        ui.grid({ cols = cols, rows = rows or 1, gap = air(rows and GAP or 4) }, body)
    end)
end

-- The bar at every place's head: the place at each side, which of the three this one is, and the
-- way to what is set.
local ROAD = { "apps", "home", "house" }
function bar(here)
    local at = here == "apps" and 1 or here == "home" and 2 or 3
    local function key(id, props)
        props.kind = "bar"
        if here == "home" then props.tone = "{words?#fff1e8:}" end
        ui.group("", { size = "large", pad = 0 }, function()
            ui.grid({ cols = 1, rows = 1, gap = air(1) }, function() if id then ui.button(id, props) end end)
        end)
    end
    ui.split({ dir = "row", sizes = { 88, "1*", 88, BAR }, gap = 0, pad = air(4), align = "center" }, function()
        key(at > 1 and "to_" .. ROAD[at - 1], { icon = "back" })
        local function dots() ui.group("", { size = "large", pad = 0, align = "center" }, function()
            if LOOK.here == "name" then         -- a theme says how: the place's name, or a dot each
                ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function()
                    ui.label(({ "Apps", "Home", "House" })[at], { face = "caption", caps = true, align = "center", tone = here == "home" and "{words?pale:value}" or "value" })
                end)
                return
            end
            ui.split({ dir = "row", sizes = { "1*", 16, 16, 16, "1*" }, gap = 0, pad = 0 }, function()
                ui.label("", { face = "caption", caps = true })
                for i = 1, 3 do
                    ui.label("\u{2022}", { align = "center", tone = i ~= at and "dim" or here == "home" and "{words}" or nil })
                end
                ui.label("", { face = "caption", caps = true })
            end)
        end) end
        local w = PLACE_W
        ui.switch("bar_is", { dots = dots, timer = function()
            local function pill()
                ui.group("", { size = "large", pad = 0 }, function()
                    ui.grid({ cols = 1, rows = 1, gap = air(1) }, function()     -- what it is of, where there is room
                        ui.button("timer_open", { label = w >= 440 and "{timer}  {timer_for}" or "{timer}", icon = "timer", kind = "tonal" })
                    end)
                end)
            end
            if w < 700 then return pill() end
            ui.split({ dir = "row", sizes = { "1*", 320, "1*" }, gap = 0, pad = 0 }, function()
                ui.label("")
                pill()
                ui.label("")
            end)
        end })
        key(at < 3 and "to_" .. ROAD[at + 1], { icon = "forward" })
        key("more", { alone = true })
    end)
end

-- What stands over a place: a warning, a lost link. (A running timer is in its bar.)
local function strip()               -- a warning takes two lines where one is too short for it
    ui.group("", { look = "card", size = "large", pad = air(STRIP < 72 and 2 or 4), align = "center" }, function()
        ui.row("warned", { shown = "warned" }, function() ui.label("{warned}", { tone = "danger", icon = "warn", wrap = "word", lines = 2 }) end)
        ui.row("lost", { shown = "link!=ok && !word && !warned" }, function()
            ui.label("{link|map LINKS}", { tone = "danger", icon = "wifi_off" })
        end)
        ui.row("word", { shown = "word && !warned" }, function() ui.label("{word}", { icon = "warn" }) end)
    end)
end

-- A place's page: its body in the room under the bar, and under the strip while there is one.
function framed(here, body)
    local w, h = room(true)
    local strips = s.over == "yes"
    ui.split({ dir = "col", sizes = { NAV, "1*" }, gap = 0, pad = 0 }, function()    -- the bar where Home has it
        bar(here)
        ui.split({ dir = "col", sizes = strips and { STRIP, "1*" } or { "1*" }, gap = air(GAP), pad = air(GAP) }, function()
            if strips then strip() end
            body(w - 2 * GAP, h - BAR - (strips and STRIP + GAP or 0) - 3 * GAP)
        end)
    end)
end

-- Whether all that stands in `node` stands on the page itself, on no card.
local function open_all(node)
    if type(node) == "string" then return PARTS[node].open end
    for i = 3, #node do
        if not open_all(node[i]) then return false end
    end
    return true
end

-- The sizes of `head` in w x h. Where the words stand high on a wall they follow each other from the
-- top, the last with the room that is left.
local function head_sizes(head, w, h)
    local sizes = tree_sizes(head, head[1] == "row" and w or h, least_of, 0)
    if not have.up or head[1] == "row" then return sizes end
    for i = 1, #sizes - 1 do
        local part = PARTS[head[i + 2]]
        local high = part and part.deep(w - 2 * OPEN, sizes[i] - 2 * LEAN, have) or sizes[i]
        local much = math.min(sizes[i], math.tointeger(high // 1) + 5 * LEAN)
        sizes[i], sizes[#sizes] = much, sizes[#sizes] + sizes[i] - much
    end
    return sizes
end

-- Where the words of `node` stand, all of it open, in w x h at (x, y): { left, right, foot } each, in
-- pixels at 1x.
local function words_of(node, x, y, w, h, out, sizes)
    if type(node) == "string" then
        local part = PARTS[node]
        local far, high = part.reach(w - 2 * OPEN, h - 2 * LEAN, have), part.deep(w - 2 * OPEN, h - 2 * LEAN, have)
        out[#out + 1] = { x + OPEN + 8 * STEP, x + OPEN + far + 12 * STEP, y + ((have.up or part.high) and LEAN + high or (h + high) // 2) }
        return out
    end
    local row = node[1] == "row"
    for i, v in ipairs(sizes or tree_sizes(node, row and w or h, least_of, 0)) do
        words_of(node[i + 2], x, y, row and v or w, row and h or v, out)
        if row then x = x + v else y = y + v end
    end
    return out
end

-- `node` in w x h pixels at 1x: a split of its nodes, `sizes` theirs, or a part.
local function stand(node, w, h, gap, pad, sizes)
    if type(node) == "string" then return part_cell(node, w, h) end
    local row, spec = node[1] == "row", {}
    sizes = sizes or tree_sizes(node, row and w or h, least_of, gap)
    for i, v in ipairs(sizes) do spec[i] = i < #sizes and v or "1*" end
    ui.split({ dir = node[1], sizes = spec, gap = air(gap), pad = air(pad or 0) }, function()
        for i, v in ipairs(sizes) do stand(node[i + 2], row and v or w, row and h or v, gap) end
    end)
end

-- Home's rows in two: `head`, all that stands on the page itself, and `rest`, the cards under it;
-- how high the head is, the page whole where nothing is under it.
local function home_plan()
    local tree = home_tree(home_room())
    if not tree or tree[1] ~= "col" then tree = { "col", { 1 }, tree or "clock" } end
    local _, rh = home_room()
    local sizes, head, rest, up = tree_sizes(tree, rh, least_of, GAP), { "col", {} }, { "col", {} }, 0
    for i, v in ipairs(sizes) do
        local to = #rest == 2 and open_all(tree[i + 2]) and head or rest
        to[#to + 1], to[2][#to[2] + 1] = tree[i + 2], v
        if to == head then up = up + v + GAP end
    end
    return PLACE_W, PLACE_H, head, rest, #rest == 2 and PLACE_H or NAV + up
end

-- Home: the bar and what stands on the page itself on the theme's scene, the rest under it.
local function home_page()
    room(true)
    local taken = s.over == "yes"       -- the strip's room
    local w, h, head, rest, tall = home_plan()
    local rw = home_room()
    head_w, head_h = PLACE_W * FS, tall * FS      -- the beat draws it
    if picture and #head > 2 and not taken then
        said_was = nil
        function stood()
            local far, words = 0, words_of(head, 0, NAV, w, tall - NAV, {}, head_sizes(head, w, tall - NAV))
            for _, at in ipairs(words) do
                far = math.max(far, at[2] - 12 * STEP)      -- the words alone, without the air round them
                for i = 1, 3 do at[i] = at[i] * FS end
            end
            clear = { left = tall >= 230, right = w - far >= picture:keeps(tall), words = words }
        end
    end
    local function top()
        ui.group("", { look = "open", image = "scene", pad = 0 }, function()
            local parts = { NAV }
            if taken then parts[2] = STRIP end
            if #head > 2 then parts[#parts + 1] = "1*" end
            ui.split({ dir = "col", sizes = parts, gap = 0, pad = 0 }, function()
                bar("home")
                if taken then               -- in from the glass's edges, as what stands on the scene is
                    ui.split({ dir = "row", sizes = { OPEN, "1*", OPEN }, gap = 0, pad = 0 }, function()
                        ui.label("")
                        strip()
                        ui.label("")
                    end)
                end
                local under = tall - NAV - (taken and STRIP or 0)
                if #head > 3 then stand(head, w, under, 0, 0, head_sizes(head, w, under))
                elseif #head > 2 then stand(head[3], w, under, 0) end
            end)
        end)
    end
    if #rest == 2 then
        return ui.split({ dir = "col", sizes = { "1*" }, gap = 0, pad = 0 }, top)
    end
    if #head == 2 and taken then tall = tall + STRIP end
    ui.split({ dir = "col", sizes = { tall, "1*" }, gap = 0, pad = 0 }, function()
        top()
        stand(#rest > 3 and rest or rest[3], rw, h - tall - 2 * EDGE, GAP, EDGE)
    end)
end

-- -- going round ----------------------------------------------------------------

tree = nil                    -- Home's, while it is arranged
homed = false                 -- this home was set up

-- The pages are made of something else: their arrangement, their things, their margins.
function remake() s.made = s.made + 1 end
-- The place, and the page on top of it, if one is open.
function at()
    local open = ui.pages()
    return open[1], #open > 1 and open[#open] or nil
end
function on(page) return select(2, at()) == page end

-- The place shown, whether a page is open over it, and what asking has come to.
function where_now()
    local place, over = at()
    return ("%s %d %s"):format(place, over and 1 or 0, s.said)
end

calm = 0                      -- the beats Home has shown with nobody touching it
function touched() calm = 0 end

function go(page)
    ui.go(page)
    touched()
end
function beside(d)
    local place = at()
    for i, p in ipairs(ROAD) do
        if p == place and ROAD[i + d] then return go(ROAD[i + d]) end
    end
end

local setting = false                   -- Setup is open
-- A page came to the top, by a key of ours or by the console's Back.
ui.hook("shown", function()
    local place, over = at()
    s.roam = not over
    touched()
    if over ~= "warning" and warns.waits() then return ui.push("warning") end      -- nothing lies over one nobody has seen
    if over == "guard_ask" then
        if not doors.now() then return ui.close("guard_ask") end
        return ui.focus("guard_no")
    end
    setting = setting or over == "setup"
    if over then return end
    if setting then
        setting = false
        left_setup()
    end
    if not homed then return quit() end         -- Back from the first setup
    if place == "apps" then show_shelf() end
    if tree then
        tree = nil
        remake()
    end
end)
-- A page over a place, told its room; `stay` is when Home isn't to come back over it by itself.
function sheet(name, build, o)
    o.shown, o.reads = "shown", o.reads or { "made" }
    ui.page(name, function() build(room()) end, o)
end
ui.action("right", "The place to the right", function() beside(1) end,
          { keys = { "role:swipe_left" }, hint = "", when = "roam", off = "hide" })
ui.action("left", "The place to the left", function() beside(-1) end,
          { keys = { "role:swipe_right" }, hint = "", when = "roam", off = "hide" })
ui.action("to_apps", "Apps", function() go("apps") end)
ui.action("to_home", "Home", function() go("home") end)
ui.action("to_house", "House", function() go("house") end)
ui.action("to_music", "Music", function() go("house") end)
ui.action("open_app", "Open", function(id) open_app(id) end, { takes = "arg" })

ui.page("home", home_page, { title = "Home", shown = "shown", beside = { "apps", "house" }, reads = { "made", "over" } })
