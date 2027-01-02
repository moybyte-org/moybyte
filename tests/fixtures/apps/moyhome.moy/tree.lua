-- Home as cells in cells. A node is a part's id, alone in its cell, or
--
--   { "row" or "col", { share, ... }, node, ... }
--
-- its nodes beside or under one another, each with its share of the room. A
-- row holds no row and a column no column: they are one. Nothing here changes
-- the tree it is given; each answers a new one.

local function other(dir) return dir == "row" and "col" or "row" end

function tree_copy(n)
    if type(n) ~= "table" then return n end
    local out = { n[1], {} }
    for i = 3, #n do out[i], out[2][i - 2] = tree_copy(n[i]), n[2][i - 2] end
    return out
end

-- The parts in the tree, in reading order.
function tree_ids(n, out)
    out = out or {}
    if type(n) == "table" then
        for i = 3, #n do tree_ids(n[i], out) end
    elseif n then
        out[#out + 1] = n
    end
    return out
end

-- `n` as it is written above: one of one gone, a row in a row spread into it.
local function plain(n)
    if type(n) ~= "table" then return n end
    if #n == 3 then return n[3] end
    local out = { n[1], {} }
    for i = 3, #n do
        local kid, share = n[i], n[2][i - 2]
        if type(kid) == "table" and kid[1] == n[1] then
            local sum = 0
            for _, v in ipairs(kid[2]) do sum = sum + v end
            for k = 3, #kid do out[#out + 1], out[2][#out[2] + 1] = kid[k], share * kid[2][k - 2] / sum end
        else
            out[#out + 1], out[2][#out[2] + 1] = kid, share
        end
    end
    return out
end

-- The tree with `f(id)` for each part: another node, or nil for none there.
function tree_map(n, f)
    if type(n) ~= "table" then return f(n) end
    local out = { n[1], {} }
    for i = 3, #n do
        local kid = tree_map(n[i], f)
        if kid then out[#out + 1], out[2][#out[2] + 1] = kid, n[2][i - 2] end
    end
    if #out < 3 then return nil end
    return plain(out)
end

-- Part `id`'s cell in two halves along `dir`, `new` in the second.
function tree_split(n, id, dir, new)
    return tree_map(n, function(p) return p == id and { dir, { 1, 1 }, p, new } or p end)
end

function tree_remove(n, id)
    return tree_map(n, function(p) return p ~= id and p or nil end)
end

-- `new` in `id`'s cell; a part that stands elsewhere changes places with it.
function tree_swap(n, id, new)
    return tree_map(n, function(p) return p == id and new or p == new and id or p end)
end

-- The least room the tree takes, `least(id)` answering a part's own, `gap` between cells.
function tree_least(n, least, gap)
    if type(n) ~= "table" then return least(n) end
    local along, across = gap * (#n - 3), 0
    for i = 3, #n do
        local w, h = tree_least(n[i], least, gap)
        along = along + (n[1] == "row" and w or h)
        across = math.max(across, n[1] == "row" and h or w)
    end
    if n[1] == "row" then return along, across end
    return across, along
end

-- What each node of `n` gets of `room`, whole pixels: its share, and none less than its least while
-- another has more than its own.
function tree_sizes(n, room, least, gap)
    local out, mins, sum, free = {}, {}, 0, room - gap * (#n - 3)
    for i = 3, #n do
        local w, h = tree_least(n[i], least, gap)
        mins[i - 2], sum = n[1] == "row" and w or h, sum + n[2][i - 2]
    end
    local held, need, shares = {}, 0, n[2]
    for _, m in ipairs(mins) do need = need + m end
    if need >= free then shares, sum, mins = mins, need, {} end     -- no room for them all: each as short of it
    repeat
        local again, left, share = false, free, sum
        for i, m in pairs(held) do left, share = left - m, share - shares[i] end
        for i, v in ipairs(shares) do
            if not held[i] then
                out[i] = left * v / share
                if out[i] < (mins[i] or 0) then held[i], out[i], again = mins[i], mins[i], true end
            end
        end
    until not again
    local at, was = 0, 0
    for i, v in ipairs(out) do
        at = at + v
        local to = i == #out and free or math.floor(at + 0.5)
        out[i], was = to - was, to
    end
    return out
end

-- Whether what a file held is a tree: `known(id)` for each part, none twice.
function tree_ok(n, known, seen, dir)
    seen = seen or {}
    if type(n) == "string" then
        if seen[n] or not known(n) then return false end
        seen[n] = true
        return true
    end
    if type(n) ~= "table" or (n[1] ~= "row" and n[1] ~= "col") or n[1] == dir or type(n[2]) ~= "table"
       or #n < 4 or #n > 10 or #n[2] ~= #n - 2 then return false end
    for i = 3, #n do
        local v = n[2][i - 2]
        if type(v) ~= "number" or not (v > 0 and v < 1e6) or not tree_ok(n[i], known, seen, n[1]) then return false end
    end
    return true
end
