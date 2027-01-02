-- Arranging Home, and what another theme changes of it.
--
-- Home as it is, its parts still: a press takes hold of a cell, a drag between two makes one larger
-- and the other smaller, down to what each needs. A cell is cut in two, beside or under, with a part
-- chosen for the new half; its part goes, or another comes in its place.

local back, cells, cuts = {}, {}, {}                -- the trees it was, each pane's part, each divider's sizes
local MOST = 12                                     -- the parts on one page
local how = "row"                                   -- what the part chosen in the list is for

-- The page's keys: a row of six where it is wide, else a row at its head and one at its foot.
local CUT = 12                                      -- between two cells: a divider a finger takes
local arrange_w, arrange_h = 320, 240                -- its page's
local function arrange_room()
    local w, h = arrange_w, arrange_h
    CUT = math.min(12 * STEP, GAP)
    local two = h > w or w < 440
    return w - 2 * CUT, h - (two and 2 or 1) * (BAR + CUT) - 2 * CUT, two
end
local function fits_in(t)
    local lw, lh = tree_least(t, least_of, GAP)
    local w, h = home_room()
    if lw > w or lh > h then return false end
    lw, lh = tree_least(t, least_of, CUT)
    w, h = arrange_room()
    return lw <= w and lh <= h
end

-- The page again, for the tree as it is now.
local function arrange_again()
    prefs.set("tree_" .. way(), tree)
    TREES[way()] = tree
    s.undone = #back > 0
    for i = 1, CUTS do s["cut" .. i] = nil end      -- the page starts at the tree's sizes
    remake()
end
local function now_is(t)
    back[#back + 1] = tree
    if #back > 40 then table.remove(back, 1) end
    tree = t
    arrange_again()
end

-- A divider let go: the split it is in takes the sizes it left.
function cut_moved()
    local moved = false
    local function read_cut(node)
        if type(node) == "string" then return node end
        local out = { node[1], {} }
        for i = 3, #node do out[i], out[2][i - 2] = read_cut(node[i]), node[2][i - 2] end
        local c = cuts[node]
        if not c then return node end       -- the page is still to be built
        for i, k in ipairs(c.at) do
            local v = s["cut" .. k]
            if v and v ~= c.sizes[i] * FS then moved, c.moved = true, true end
        end
        if c.moved then
            local left = c.room
            for i, k in ipairs(c.at) do
                out[2][i] = (s["cut" .. k] or c.sizes[i] * FS) / FS
                left = left - out[2][i]
            end
            out[2][#out[2]] = math.max(1, left)
        end
        return out
    end
    local t = read_cut(tree)
    if moved then now_is(t) end
end

ui.action("arrange", "Arrange", function()
    tree, back, s.undone = home_tree(home_room()), {}, false
    ui.close("more")
    ui.push("arrange")
end, { icon = "layout" })
ui.action("arranged", "Done", function() ui.close("arrange") end, { icon = "check" })
ui.action("arrange_undo", "Undo", function()
    tree = table.remove(back)
    arrange_again()
end, { icon = "undo", when = "undone", off = "grey" })

local function at_cell() return cells[s.at or ""] or tree_ids(tree)[1] end
local function with(id, new)
    if how == "swap" then return tree_swap(tree, id, new) end
    return tree_split(tree, id, how, new)
end
local function all_parts()
    local out = {}
    for id in pairs(PARTS) do out[#out + 1] = id end
    for id in pairs(APPS) do out[#out + 1] = "app:" .. id end
    table.sort(out, function(a, b) return PARTS[a].name < PARTS[b].name end)
    return out
end
local function choose_for(what)
    how = what
    local mine, stands, rows, few = at_cell(), {}, {}, false
    for _, id in ipairs(tree_ids(tree)) do stands[id] = true end
    for _, id in ipairs(all_parts()) do
        local part = PARTS[id]
        if part.fits(have) and id ~= mine and (what == "swap" or not stands[id]) then
            if fits_in(with(mine, id)) then
                rows[#rows + 1] = { id = id, name = part.name, icon = part.icon, is = stands[id] and "Changes places" or "" }
            else
                few = true
            end
        end
    end
    s.spare:set(rows)
    s.none = few and "No part fits in this cell" or "Every part is on Home already"
    s.few, s.adding = few and #rows > 0, ({ row = "Beside ", col = "Below ", swap = "Instead of " })[what] .. PARTS[mine].name
end
ui.action("cut_beside", "Beside", function() choose_for("row") end, { icon = "plus" })
ui.action("cut_under", "Below", function() choose_for("col") end, { icon = "plus" })
ui.action("cell_swap", "Swap", function() choose_for("swap") end, { icon = "retry" })
ui.action("cell_away", "Remove", function()
    if #tree_ids(tree) > 1 then now_is(tree_remove(tree, at_cell())) end
end, { icon = "trash" })
ui.action("add_close", "Close", function() s.adding = "" end)
ui.action("add", "Add", function(row)
    s.adding = ""
    if #tree_ids(tree) < MOST or how == "swap" then now_is(with(at_cell(), row.id)) end
end, { takes = "row" })

sheet("arrange", function(w, h)
    arrange_w, arrange_h = w, h
    local two
    w, h, two = arrange_room()
    cells, cuts = {}, {}
    local npane, ncut = 0, 0
    -- its keys take room Home has: all the parts are there all the same, each a little smaller
    local mw, mh = tree_least(tree, least_of, CUT)
    mw, mh = math.min(1, w * 0.9 / mw), math.min(1, h * 0.9 / mh)
    local function pane(node, pw, ph, props)
        local lw, lh = tree_least(node, least_of, CUT)
        if type(node) == "string" then
            npane = npane + 1
            cells["c" .. npane] = node
            props.min, props.head, props.still = { lw * mw // 1 | 0, lh * mh // 1 | 0 }, false, true
            return ui.pane("c" .. npane, props, function()
                ui.split({ dir = "row", sizes = { "1*" }, gap = 0, pad = 0 }, function() part_cell(node, pw, ph) end)
            end)
        end
        local row = node[1] == "row"
        local c = { sizes = tree_sizes(node, row and pw or ph, least_of, CUT), at = {}, room = (row and pw or ph) - CUT * (#node - 3) }
        cuts[node], props.gap = c, air(CUT)
        for i = 1, #c.sizes - 1 do
            ncut = ncut + 1
            c.at[i] = ncut
        end
        ui.panes(node[1], "s" .. ncut, props, function()
            for i, v in ipairs(c.sizes) do
                pane(node[i + 2], row and v or pw, row and ph or v,
                     c.at[i] and { size = "cut" .. c.at[i], start = v } or { grow = true })
            end
        end)
    end
    local function row(n, body)
        ui.group("", { size = "large", pad = 0 }, function() ui.grid({ cols = n, rows = 1, gap = air(6) }, body) end)
    end
    local function key(act, kind)
        ui.button(act, { kind = kind, icon = (w < 440 or not two and w < 560) and "" or nil })     -- the words alone where it is narrow
    end
    local function four()
        for _, act in ipairs({ "cut_beside", "cut_under", "cell_swap", "cell_away" }) do key(act) end
    end
    local function done() key("arranged", "primary") end
    ui.split({ dir = "col", sizes = two and { BAR, "1*", BAR } or { "1*", BAR }, gap = air(CUT), pad = air(CUT) }, function()
        if two then
            ui.split({ dir = "row", sizes = { 96, "1*", 96 }, gap = air(6), pad = 0, align = "center" }, function()
                row(1, function() key("arrange_undo") end)
                ui.group("", { size = "large", pad = 0, align = "center" }, function() ui.label("Arrange", { align = "center", caps = true }) end)
                row(1, done)
            end)
        end
        if type(tree) == "string" then          -- a part alone is a cell to hold, too
            ui.panes("row", "s0", { focused = "at", gap = air(CUT) }, function() pane(tree, w, h, { grow = true }) end)
        else
            pane(tree, w, h, { focused = "at" })
        end
        if two then return row(4, four) end
        row(6, function()
            key("arrange_undo")
            four()
            done()
        end)
    end)
    ui.dialog("{adding}", { buttons = { "add_close" }, shown = "adding" }, function()
        ui.group("", { size = "large" }, function()
            ui.rows("spare", { empty = "{none}" }, function()
                ui.link("add", { label = "{.name}", icon = "{.icon}", value = "{.is}" })
            end)
        end)
        ui.label("The parts that need more room are left out.", { tone = "dim", wrap = "word", lines = 2, shown = "few" })
    end)
end, { title = "Arrange", stay = true })

-- -- the theme ------------------------------------------------------------------

-- The page in the console's theme, whenever that moves. It is built again only for other margins.
local shape_was
function dress()
    DESK = ui.sys.desk
    LOOK, dark = Look(), not theme.light()
    picture, scene_is = Scene(LOOK), ""
    have.look, have.scene, have.up = LOOK, picture ~= nil, picture and picture.up
    if not picture then s.scene, scene_step = nil, nil end
    local shape = { tostring(have.scene), tostring(have.up) }
    for _, k in ipairs({ "here", "chip", "loud", "edge", "gap", "pad", "keys" }) do shape[#shape + 1] = tostring(LOOK[k]) end
    for id, v in pairs(LOOK.shares or {}) do shape[#shape + 1] = id .. v end
    table.sort(shape)
    shape = table.concat(shape, " ")
    if shape_was and shape ~= shape_was then remake() end
    shape_was = shape
end
ui.hook("themed", function()
    dress()
    show_scene()
end)
ui.hook("moving_is", function() prefs.set("still", not s.moving) show_scene() end)
