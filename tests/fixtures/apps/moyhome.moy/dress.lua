-- Moy's room in a theme's own dressing: what stands in it, the town outside and the colours are the
-- theme's data (`home.dress` of its theme.json, docs/theme_and_shell_2026-11.md §2), so only the theme
-- that is on is in memory. Where each piece stands (room.lua), the hours, the weather (weather.lua) and
-- Moy (moy.lua) are the same in every one.
--
--   DRESS.read(dress) -> it with its colours as numbers, or nil where it lacks what a picture needs
--   DRESS.light(g, o)        what room.lua's light_of leaves to it
--   DRESS.piece(pen, g, name, x, y, w, h, u, lean)   one of its pieces in the box x, y, w, h
--   DRESS.sheet(pen, g, points)      paper with the theme's line round it
--   DRESS.sky, DRESS.town, DRESS.fog, DRESS.curtains (pen, o, g)
--   DRESS.lined(pen, g, act, first)    what a pen holds of Moy, his things after the first `first`
--
-- A piece is a list of shapes, each a text: "kind colour numbers ... :when", as "r w -11 0 11 100000".
-- A number is in units of the piece (`u`
-- pixels), its thousands in hundredths of the box: 50012 is the middle and 12 units, 99926 the far
-- edge less 74. A colour is a name, or two, the upper/the lower; where the theme has a line, `s`
-- is the glass and `t` the line on it. The kinds:
--   r x y w h corner   rectangle          b x y w h studs corner   a brick, darker at its foot
--   d x y w h n        n studs in a row   e x y rx ry, c x y r     ellipse, circle
--   p x y ..           polygon            h x y r                  half a disc, its flat side down
--   l x y x y wide     line               f x y way long wide bend leaf
--   s x y top wide     a stem that leans
-- and o, q, E, F: r, p, e, f with the theme's line round them. `when` is a text of letters that
-- must all hold: z asleep, a awake, L the lamp is lit, D dark, l the town's lights are on, o off,
-- n snow, w he is watering, u he isn't; B is behind, and paler; a digit is how far it leans in the wind.
-- A piece with `_small` after its name stands for it on a small picture.

local floor, max, min, sin = math.floor, math.max, math.min, math.sin
local mix, clamp = PEN.mix, PEN.clamp

DRESS = {}

-- "#rrggbb"; "!" before it: it shines by itself; "@25" after it: as solid as that.
local function colour(t)
    local own, hex, solid = t:match("^(!?)#(%x+)@?(%d*)$")
    if not hex then return { c = 0 } end
    return { c = tonumber(hex, 16), own = own == "!", a = tonumber(solid) and tonumber(solid) / 100 }
end
local function number(t) return colour(t).c end

-- A shape's text as { kind, colour or { upper, lower }, numbers ..., when = its letters }.
local function shape(text)
    local it = { when = "" }
    for word in tostring(text):gmatch("%S+") do
        if #it == 1 then
            local up, lo = word:match("^(.+)/(.+)$")
            it[2] = up and { up, lo } or word
        elseif word:sub(1, 1) == ":" then it.when = word:sub(2)
        else it[#it + 1] = #it == 0 and word or tonumber(word) or 0 end
    end
    return it
end

function DRESS.read(d)
    if type(d) ~= "table" or type(d.colors) ~= "table" or type(d.pieces) ~= "table" then return nil end
    for _, name in ipairs(d.line and { "a", "b", "Y" } or {}) do if not d.colors[name] then return nil end end
    if not d.line and type(d.wall) ~= "table" then return nil end
    local D = { line = d.line, pieces = {}, pencil = d.pencil, can = d.can, recolor = {}, things = {} }
    for _, from in ipairs({ "colors", "dark" }) do
        D[from] = {}
        for name, c in pairs(d[from] or {}) do
            local two = type(c) == "table"
            local one = colour(two and c[1] or c)
            one.foot = two and number(c[2])
            D[from][name] = one
        end
    end
    for name, list in pairs(d.pieces) do
        D.pieces[name] = {}
        for i, text in ipairs(list) do D.pieces[name][i] = shape(text) end
    end
    for from, to in pairs(d.recolor or {}) do D.recolor[tonumber(from, 16)] = D.colors[to].c end
    for act, map in pairs(d.things or {}) do
        D.things[act] = {}
        for from, to in pairs(map) do D.things[act][tonumber(from, 16)] = to end
    end
    for _, name in ipairs({ "wall", "skin", "quilt" }) do
        D[name] = d[name] and {}
        for k, v in pairs(d[name] or {}) do
            if type(v) == "table" then
                D[name][k] = {}
                for i, c in ipairs(v) do D[name][k][i] = number(c) end
            else
                D[name][k] = type(v) == "string" and number(v) or v
            end
        end
    end
    return D
end

function DRESS.light(g, o)
    local D, night, h = g.D, g.night, g.h
    g.skin, g.act, g.sky = D.skin, o.act, o.sky
    if D.line then                              -- ink on paper; the glass is black in the dark
        local names = o.dark and D.dark or D.colors
        g.names, g.paper, g.ink, g.shine = names, names.a.c, names.b.c, D.colors.Y.c
        g.glass = (night or g.dim or o.sky == "snow") and 0 or 0xffffff
        g.pen = 0xffffff - g.glass
        g.wall, g.wall2 = g.paper, g.paper
        g.L = function(c) return c end
        g.shade = g.L
        return
    end
    g.names = D.colors
    local W, day, grey = D.wall, clamp(min((h - 7) / 2, (19.8 - h) / 3), 0, 1), WEATHER.kinds[o.sky].wall
    for i, name in ipairs({ "wall", "wall2" }) do
        local c = night and W.night[i] or mix(W.low[i], W.day[i], day)
        if grey then c = mix(c, W.grey[night and 3 or g.dim and 2 or 1], (g.dim and .8 or .6) * (i == 2 and .8 or 1)) end
        g[name] = c
    end
    local deep = night and (g.lamp > 0 and .16 or .4) or g.dim and .34 or 0
    local lx, far = g.P.lamp[1], 330 * g.k
    function g.shade(c, x)
        if deep == 0 then return c end
        local q = deep
        if night and g.lamp > 0 and x then q = q + .12 * (1 - math.exp(-((x - lx) / far) ^ 2)) end
        return mix(c, night and 0x3f2f9c or 0x5a6890, q)
    end
    g.L = function(c, x) return g.shade(D.recolor[c] or c, x) end
end

-- A polygon with its sides `w` further out.
local function grown(p, w)
    local n, area, out = #p, 0, {}
    for i = 1, n, 2 do
        local j = i + 2 > n and 1 or i + 2
        area = area + p[i] * p[j + 1] - p[j] * p[i + 1]
    end
    local s = area > 0 and w or -w
    local function away(i)                      -- of the side from the corner at i on
        local j = i + 2 > n and 1 or i + 2
        local dx, dy = p[j] - p[i], p[j + 1] - p[i + 1]
        local l = math.sqrt(dx * dx + dy * dy)
        if l == 0 then l = 1 end
        return dy / l, -dx / l
    end
    for i = 1, n, 2 do
        local ax, ay = away(i == 1 and n - 1 or i - 2)
        local bx, by = away(i)
        local d = max(.35, 1 + ax * bx + ay * by)
        out[i], out[i + 1] = p[i] + (ax + bx) / d * s, p[i + 1] + (ay + by) / d * s
    end
    return out
end

function DRESS.sheet(pen, g, p)
    pen:p(grown(p, max(1.3, g.D.line * g.k)), g.ink)
    pen:p(p, g.paper)
end

local KIND = {}                     -- each (pen, s): s the item's numbers in the picture's pixels, and more
function KIND.r(pen, s) pen:r(s.x, s.y, s.w, s.h, s:u(7), s.c, s.a) end
function KIND.o(pen, s)
    local q, t = s:u(7), s.line
    pen:r(s.x, s.y, s.w, s.h, q, s.ink)
    pen:r(s.x + t, s.y + t, s.w - 2 * t, s.h - 2 * t, max(0, q - t), s.c)
end
function KIND.b(pen, s)
    local k, n = s.k, s[7] or 0
    local z = s.w / max(n, 1)
    local wide = min(z * .56, 15 * k)
    for i = 0, n - 1 do pen:r(s.x + z * (i + .5) - wide / 2, s.y - 4.5 * k, wide, 6.5 * k, 1.2 * k, s.c) end
    pen:r(s.x, s.y, s.w, s.h, (s[8] or 2.5) * k, s.h > 7 * k and { s.c, s.foot, 1 - 4 * k / s.h } or s.c)
end
function KIND.d(pen, s)
    local z = s.w / s[7]
    for i = 0, s[7] - 1 do pen:r(s.x + z * (i + .2), s.y, z * .6, s.h, s.k * 1.5, s.c) end
end
function KIND.e(pen, s) pen:e(s.x, s.y, s.w, s.h, s.c) end
function KIND.E(pen, s)
    pen:e(s.x, s.y, s.w, s.h, s.ink)
    pen:e(s.x, s.y, s.w - s.line, s.h - s.line * (s.w > 2 * s.h and .8 or 1), s.c)
end
function KIND.c(pen, s) pen:c(s.x, s.y, s:u(5), s.c, s.a) end
function KIND.h(pen, s) pen:pie(s.x, s.y, s.w, 180, 360, s.c) end
local function points(s)
    local p = {}
    for i = 3, s.n, 2 do p[i - 2], p[i - 1] = s:at(i, "x"), s:at(i + 1, "y") end
    return p
end
function KIND.p(pen, s) pen:p(points(s), s.c) end
function KIND.q(pen, s)
    local p = points(s)
    pen:p(grown(p, s.line), s.ink)
    pen:p(p, s.c)
end
function KIND.l(pen, s) pen:line(s.x, s.y, s:at(5, "x"), s:at(6, "y"), s:u(7), s.c) end
function KIND.s(pen, s) pen:line(s.x - s.off, s.y, s.x, s:at(5, "y"), s:u(6), s.c) end
function KIND.f(pen, s) pen:p(PEN.leaf(s.x, s.y, s[5], s:u(6), s:u(7), s[8] or 0), s.c) end
function KIND.F(pen, s)
    local p = PEN.leaf(s.x, s.y, s[5], s:u(6), s:u(7), s[8] or 0)
    pen:p(grown(p, s.line * .8), s.ink)
    pen:p(p, s.c)
end

function DRESS.piece(pen, g, name, X, Y, W, H, u, lean)
    local D, k = g.D, g.k
    local list, outside = g.small and D.pieces[name .. "_small"] or D.pieces[name], name:find("^town") ~= nil
    local is = { z = g.act == "sleep", a = g.act ~= "sleep", L = g.lamp > 0, D = g.lamp == 0, l = g.town_lit,
                 o = not g.town_lit, n = g.sky == "snow", w = g.act == "water", u = g.act ~= "water" }
    local function there(when)
        for ch in when:gmatch("%a") do if is[ch] == false then return false end end
        return true
    end
    local Item = {}
    Item.__index = function(s, i) return Item[i] or type(i) == "number" and i <= s.n and s.it[i] or nil end
    function Item.u(s, i) return (i <= s.n and s.it[i] or 0) * u end
    function Item.at(s, i, side)
        local v = i <= s.n and s.it[i] or 0
        local part = floor((v + 500) / 1000)
        local units = (v - part * 1000) * u
        if side == "x" then return X + s.off + units + part * W / 100 end
        if side == "y" then return Y + units + part * H / 100 end
        return units + part * side / 100
    end
    for _, it in ipairs(list or {}) do
        local n, when = #it, it.when
        if KIND[it[1]] and n > 3 and there(when) then
            local s = setmetatable({ it = it, n = n, k = k, off = 0, line = max(1.3, (D.line or 0) * k), ink = outside and g.pen or g.ink }, Item)
            if lean then s.off = lean(tonumber(when:match("%d")) or 0, it[3]) end
            s.x, s.y, s.w, s.h = s:at(3, "x"), s:at(4, "y"), s:at(5, W), s:at(6, H)
            local function shade(c)
                if outside then return g.town(c, when:find("B", 1, true)) end
                return g.shade(c, s.x)
            end
            local function find(t)
                local c = D.line and (t == "s" and { c = g.glass } or t == "t" and { c = g.pen }) or g.names[t] or D.colors[t]
                return c.own and c.c or shade(c.c), c
            end
            if type(it[2]) == "table" then s.c = { find(it[2][1]), (find(it[2][2])) }
            else
                local c, all = find(it[2])
                s.c, s.a, s.foot = c, all.a, all.foot and shade(all.foot) or c
            end
            KIND[it[1]](pen, s)
        end
    end
end

-- -- the window ----------------------------------------------------------------------------------

-- A cloud in ink, and `fill` laid in it, where that is another colour.
local function cloud(pen, g, x, y, z, fill)
    local t = max(1.2, g.D.line * g.k) / z
    for i = 0, fill == g.pen and 0 or 1 do
        local c, d = i == 0 and g.pen or fill, i * t
        for _, p in ipairs({ { -50, 22 }, { -12, 38 }, { 36, 28 } }) do
            pen:pie(x + p[1] * z, y - d * z, (p[2] - 2 * d) * z, 180, 360, c)
        end
        pen:r(x + (d - 72) * z, y - (i == 0 and 5 or d * 2) * z, (136 - 2 * d) * z, (i == 0 and 5 or d) * z, 0, c)
    end
end

-- The sky in ink: black by night and in rain and snow; the sun and the moon shine.
function DRESS.sky(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local k, n, sky, night, small, hr = g.k, o.slow, o.sky, g.night, g.small, g.h
    local open = not WEATHER.kinds[sky].wall
    local big, t = max(min(k, h / 190), .5), max(1.2, g.D.line * k)
    pen:r(x, y, w, h, 0, g.glass)
    if night and open then
        for i = 0, (small and 5 or sky == "clear" and 14 or 7) - 1 do
            local R = PEN.dice(i * 53 + 11)
            local sx, sy = x + R(w * .04, w * .96), y + R(h * .04, h * .5)
            pen:c(sx, sy, (small and .8 or i % 3 ~= 0 and 1.6 or 2.6) * (PEN.slot(n, 3) % 13 == i and .5 or 1), g.pen)
        end
    end
    local moon = night and hr > 19 or hr < 5.6
    local m = moon and (hr + 4) % 24 / 9.8 or g.sun
    local sx, sy, r = x + w * (.1 + .8 * m), y + h * (.62 - (moon and .36 or .42) * sin(clamp(m, 0, 1) * math.pi)), 25 * big
    if open and (moon or not night) then
        pen:c(sx, sy, r, g.shine)
        if moon then pen:c(sx - r * .45, sy - r * .22, r * .92, g.glass) end
    end
    local function cross(X, Y, z, wide, at, v)      -- a cloud that goes `wide` and comes again, `v` a second
        pen:moving({ x = at, vx = v * k, sx = wide }, function() cloud(pen, g, X, Y, z * k, g.glass) end)
    end
    if sky == "clear" then cross(x - 50 * k, y + h * .42, .5, w + 100 * k, w * .2, 1.5)
    elseif sky == "partly" then
        cross(sx - 150 * k, sy + 22 * k, 1.05, 300 * k, 0, 3.75)
        cross(x - 60 * k, y + h * .3, .6, w + 140 * k, w * .75, 1.5)
    elseif sky == "wind" then
        for _, s in ipairs({ { .1, .16, 150 }, { .6, .32, 110 }, { .3, .5, 130 } }) do
            local l = s[3] * k
            local cx, cy = x - l * .6, y + h * s[2]
            pen:moving({ x = w * s[1], vx = 26 * k, sx = w + l }, function()
                pen:way({ { cx - l * .5, cy + 5 * k }, { cx, cy - 3 * k }, { cx + l * .45, cy + 2 * k } }, t, t, g.pen, 1, 3)
            end)
        end
    elseif sky == "fog" then
        for _, s in ipairs({ { .5, .1, 2, .2 }, { .36, .55, 3, .32 }, { .6, .3, 1, .49 }, { .42, .8, 2, .65 } }) do
            local l = w * s[1]
            pen:moving({ x = w * s[2], vx = s[3] * .5 * k, sx = w + l }, function() pen:r(x - l, y + h * s[4], l, t, t / 2, g.pen) end)
        end
    else
        local hard, go = WEATHER.heavy[sky], w + 170 * k
        for i, c in ipairs({ { 1.15, .26, .2 }, { 1.35, .42, .27 }, { 1, .2, .18 } }) do
            pen:moving({ x = (i - 1) * go / 3, vx = hard and 0 or 1.5 * k, sx = go }, function()
                cloud(pen, g, x - 80 * k, y + h * c[sky == "cloud" and 2 or 3],
                      c[1] * k * (small and 1.2 or 1), sky == "storm" and i ~= 2 and g.shine or hard and g.pen or g.glass)
            end)
        end
        if hard then pen:r(x, y, w, h * .07, 0, g.pen) end
    end
end

local GUST, BLOWN = 8, 11               -- how far a step of a thing leans in the wind
function DRESS.town(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local sky, night, hr, wet, dull = o.sky, g.night, g.h, WEATHER.heavy[o.sky], WEATHER.kinds[o.sky].wall
    g.town_lit = night and hr > 19 or hr > 17.3 or wet and hr > 6 and hr < 22.5 or false
    function g.town(c, back)
        if g.pen then return c end
        if night then c = mix(c, 0x1f1c58, back and .66 or .5)
        elseif wet then c = mix(c, 0x222b46, back and .72 or .5)
        elseif dull then c = mix(c, 0x8d97b4, .2)
        elseif back then c = mix(c, 0xcfd8fb, .45) end
        return sky == "fog" and mix(c, g.low, back and .78 or .45) or c
    end
    local u = min(g.k, h / 200)
    local gust = sky == "wind" and GUST * u or wet and 7 * u or 0
    DRESS.piece(pen, g, "town", x, y + h, w, w, u, function(step) return -gust * step end)
end

-- Fog in ink: bars of the glass's own colour over the town.
function DRESS.fog(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    for i = 0, 3 do pen:r(x, y + h * (.38 + i * .155), w, h * (g.small and .1 or .085), 0, g.glass) end
end

function DRESS.curtains(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local gust = o.sky == "wind" and BLOWN * g.k or 0
    WEATHER.blows(pen, o, 0, 4 * g.k, function()
        DRESS.piece(pen, g, "curtains", x, y, w, h, g.k,
                    function(step, from) return gust * step * (from < 0 and .6 * (g.P.blow or 1) or -1) end)
    end)
end

-- -- Moy and his things in ink -------------------------------------------------------------------

-- What a colour of theirs becomes: W white and B black, each with a line of the other round it, P
-- the paper with a line of the ink, I ink, X nothing, Y what shines; w and b have no line.
function DRESS.lined(pen, g, act, first)
    local D, held, wide = g.D, pen:let(), max(1.6, 3.4 * g.P.m / 146)
    local map, worn, always = D.things[act] or {}, D.things.worn or {}, D.things.always or {}
    local cup = act == "mug" or act == "watch" or act == "snow"
    local COLOUR = { W = 0xffffff, w = 0xffffff, Y = g.shine, P = g.paper, I = g.ink }
    local LINE = { W = 0, Y = 0, B = 0xffffff, P = g.ink }
    local over = {}
    for i, s in ipairs(held) do
        local c, his, v = type(s.c) == "table" and s.c[1] or s.c, i <= first, nil
        if his then v = worn[c] else v = map[c] end
        v = v or always[c]
        if not v then
            v = c == g.shine and "Y" or (c >> 16) * 30 + (c >> 8 & 255) * 59 + (c & 255) * 11 > 12000 and "w" or "b"
            if v == "w" and act == "play" and not his then v = "Y" end          -- his console's screen
        end
        if cup and not his and i <= first + 4 then          -- steam: the middle of its curl, thin
            local p, q, at = s.at, 1.3 * g.P.m / 146, {}
            for j = 0, 3 do
                local mx, my = (p[2 * j + 1] + p[15 - 2 * j]) / 2, (p[2 * j + 2] + p[16 - 2 * j]) / 2
                at[2 * j + 1], at[2 * j + 2], at[15 - 2 * j], at[16 - 2 * j] = mx - q, my, mx + q, my
            end
            s.at, v = at, "b"
        end
        s.c, s.a = COLOUR[v] or 0, s.a > 0 and v ~= "X" and 1 or 0
        pen.tag = s.tag
        if his then
            pen:put(s.kind, s.c, s.a, s.at)
        else
            local z, at = s.at, s.at
            if #z > 5 then at = grown(z, wide)
            elseif #z == 5 then at = { z[1] - wide, z[2] - wide, z[3] + 2 * wide, z[4] + 2 * wide, z[5] + wide }
            elseif #z == 4 then at = { z[1], z[2], z[3] + wide, z[4] + wide }
            elseif z[3] > 0 then at = { z[1], z[2], z[3] + wide } end
            pen:put(s.kind, LINE[v] or 0, LINE[v] and s.a or 0, at)
            over[#over + 1] = s
        end
    end
    for _, s in ipairs(over) do
        pen.tag = s.tag
        pen:put(s.kind, s.c, s.a, s.at)
    end
    pen.tag = nil
end
