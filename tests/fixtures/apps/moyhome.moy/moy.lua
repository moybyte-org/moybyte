-- Moy in his room (room.lua), after docs/design/moy_island_characters/moy.svg: its numbers and
-- colours, his corners ellipses, so that he can lean, stretch and bend. He has no arms and no
-- hands: what he uses stands before him under his face, rides on his head or is pushed with his body.
--
--   MOY.doing(hour, sky) -> what he does at that hour of the clock in that weather
--   MOY.draw(pen, o, g)  him at it: o.act, at his own step o.step; as many shapes at every step

local sin, cos, min, max, sqrt, pi = math.sin, math.cos, math.min, math.max, math.sqrt, math.pi
local mix, clamp = PEN.mix, PEN.clamp
local C = PEN.colours

local DAY = { { 0, "sleep" }, { 6, "mug" }, { 8, "water" }, { 10, "draw" }, { 13, "blocks" }, { 15.5, "play" },
              { 17.5, "read" }, { 20, "records" }, { 22.5, "sleep" } }
MOY = {}
function MOY.doing(hour, sky)
    if (WEATHER.heavy[sky] or sky == "rain" or sky == "sleet") and hour >= 13 and hour < 17.5 then return "watch" end
    if sky == "snow" and hour >= 8 and hour < 10 then return "snow" end
    local act
    for _, d in ipairs(DAY) do if hour >= d[1] then act = d[2] end end
    return act
end

-- An arc's points, x and y in turn, `n` pieces from a to b degrees.
local function arc(x, y, r, a, b, n, out)
    out = out or {}
    for i = 0, n do
        local t = (a + (b - a) * i / n) * pi / 180
        out[#out + 1] = x + cos(t) * r
        out[#out + 1] = y + sin(t) * r
    end
    return out
end
local function eight(x, y, w, h, q)     -- a rectangle, its corners cut
    q = min(q, w / 2, h / 2) * .62
    return { x + q, y, x + w - q, y, x + w, y + q, x + w, y + h - q, x + w - q, y + h, x + q, y + h, x, y + h - q, x, y + q }
end
local function lid(x, y, r, t, a, b)    -- a short bow in two halves: a closed eye, a small mouth
    local m = (a + b) / 2
    return arc(x, y, r - t, m + 3, a, 3, arc(x, y, r, a, m + 3, 3)), arc(x, y, r - t, b, m - 3, 3, arc(x, y, r, m - 3, b, 3))
end

-- His colours: his outline, his body, the hem and the boots, his eyes, the glint on his head, his
-- mouth and lids, his pupils and the edge of what he wears. A theme's dressing may have its own: `beam`,
-- light from below in one flat colour; `line`, a ring round his eyes and the glint, so thick, where
-- his body is as white as they are. `moy_until`: how many shapes there are up to the end of him.
local SKIN = { outline = 0x000000, body = 0x83769c, hem = 0x7e2553, boots = 0x7e2553, eyes = 0xfff1e8, glint = 0xc2c3c7,
               face = 0x000000, pupils = 0x000000, worn = 0x000000 }
local skin, moy_until = SKIN, 0

-- x: his middle, y: where his soles are, h: his height standing. How he is, all of it optional:
-- sit; lean, in degrees; tall, 1 as drawn; bow, how far his face sinks when he bends forward; eyes
-- open, half, closed, blink or happy; lx, ly, where he looks; mouth smile, small or o; bare, no boots;
-- glow { tint, how much }, light from below; scarf, its end by `sway` from -1 to 1; rug, a blanket
-- round him; lift; step, a boot raised. Answers the way from his own numbers to the picture's.
local function moy(pen, x, y, h, is)
    local k, a, tall, bow = h / 146, (is.lean or 0) * pi / 180, is.tall or 1, is.bow or 0
    local BLACK, BODY, WHITE, line = skin.outline, skin.body, skin.eyes, skin.line
    local ca, sa, drop, wide, lift = cos(a), sin(a), is.sit and 13 or 0, 1 / sqrt(tall), is.lift or 0
    local function T(u, v)
        local X, Y = (u - 80) * k * wide, (v + drop - 156.5) * k * tall
        return x + X * ca - Y * sa, y - lift * k + X * sa + Y * ca
    end
    local function P(points, c, sink)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = T(points[i], points[i + 1] + (sink or 0)) end
        pen:p(at, c)
    end
    local function R(u, v, r, c)
        local X, Y = T(u, v)
        pen:e(X, Y, r * k * wide, r * k * tall, c)
    end
    local function face(points, c) P(points, c, bow) end
    local function boots()
        if is.bare then return end
        for _, f in ipairs({ 27, 87 }) do
            local up = is.step and f == 87 and 5 or 0
            local function boot(u, v, w, t, q, c)
                pen:r(x + (u - 80) * k, y - lift * k + (v - up - 156.5) * k, w * k, t * k, q * k, c)
            end
            boot(f - 3.5, 127.5, 41, 29, 12.5, BLACK)
            boot(f + 3.5, 134.5, 27, 15, 5.5, skin.boots)
        end
    end
    -- his outline and his body: straight sides as polygons, corners as ellipses
    local function shell(e, foot, c)
        P({ 34, 15 - e, 95, 15 - e, 105 + e, 25, 105 + e, foot, 15 - e, foot, 15 - e, 34 }, c)
        R(34, 34, 19 + e, c)
        R(95, 25, 10 + e, c)
        P({ 90, 55 - e, 133, 55 - e, 145 + e, 67, 145 + e, foot, 90, foot }, c)
        R(133, 67, 12 + e, c)
    end
    if not is.sit then boots() end
    shell(4, 117, BLACK)
    P({ 11, 116, 149, 116, 127, 139, 33, 139 }, BLACK)
    R(33, 117, 22, BLACK)
    R(127, 117, 22, BLACK)
    P({ 19, 110, 141, 110, 141, 117, 127, 131, 33, 131, 19, 117 }, skin.hem)
    R(33, 117, 14, skin.hem)
    R(127, 117, 14, skin.hem)
    shell(-4, 118, BODY)
    local white, FACE = WHITE, skin.face
    if is.glow and skin.beam then
        P({ 34, 82, 98, 82, 104, 118, 28, 118 }, skin.beam)
        FACE = skin.pupils
    elseif is.glow then
        local tint, f = table.unpack(is.glow)
        P({ 19, 72, 141, 72, 141, 118, 19, 118 }, { BODY, mix(BODY, tint, f) })
        P({ 34, 80, 98, 80, 92, 118, 40, 118 }, { mix(BODY, tint, f * .2), mix(BODY, tint, f * 1.3) })
        white = mix(WHITE, tint, f * .7)
    end
    if line then P(eight(28 - line, 28 - line, 22 + 2 * line, 10 + 2 * line, 5 + line * .6), BLACK) end
    P(eight(28, 28, 22, 10, 5), skin.glint)
    local eyes, lx, ly = is.eyes or "open", is.lx or 1, is.ly or 1
    local q = eyes == "half" and 10 or 0
    pen.tag = eyes
    for _, e in ipairs({ 40, 72 }) do
        if line then                    -- a shape in every case, so that a blink changes no count
            if eyes == "open" or eyes == "half" then face(eight(e - line, 58 + q - line, 21 + 2 * line, 22 - q + 2 * line, 5 + line * .6), BLACK)
            else pen:hold(1, T(82, 68)) end
        end
        if eyes == "closed" or eyes == "happy" then
            local one, two
            if eyes == "closed" then one, two = lid(e + 10.5, 64, 10.5, 4.5, 15, 165)
            else one, two = lid(e + 10.5, 76, 11, 4.5, 195, 345) end
            face(one, skin.face)
            face(two, skin.face)
        elseif eyes == "blink" then
            face(eight(e, 68, 21, 5, 2.5), skin.face)
            pen:hold(1, T(82, 68))
        else
            face(eight(e, 58 + q, 21, 22 - q, 5), white)
            face(eight(e + 5.5 + 4.7 * lx, 63.5 + 4.5 * ly + (q > 0 and 1 or 0), 10, q > 0 and 9 or 11, 2), skin.pupils)
        end
    end
    local mouth = is.mouth or "smile"
    pen.tag = mouth
    if mouth == "smile" then
        for s = 0, 1 do
            local at = {}
            for i = 0, 3 do
                local t = clamp((s + i / 3) / 2 + (s == 1 and -.01 or .01), 0, 1)
                local px, py, d = 46 + 40 * t, 94 + 34 * t * (1 - t), 34 * (1 - 2 * t) / 40
                local n = sqrt(1 + d * d)
                at[2 * i + 1], at[2 * i + 2] = px + d / n * 3.2, py - 3.2 / n
                at[15 - 2 * i], at[16 - 2 * i] = px - d / n * 3.2, py + 3.2 / n
            end
            face(at, FACE)
        end
    elseif mouth == "small" then
        local one, two = lid(66, 92, 11, 5.5, 15, 165)
        face(one, FACE)
        face(two, FACE)
    else
        face(eight(58, 90, 16, 19, 8), FACE)
        face(eight(62, 95, 8, 10, 4), skin.hem)
    end
    pen.tag = nil
    if is.sit then boots() end
    local function worn(points, c) P(points, c, bow * .85) end      -- it sinks with his face
    if is.scarf then                        -- once round him under his chin, a knot at the side, one end free
        local w = (is.sway or 0) * 5
        worn({ 13, 101, 46, 106.5, 108, 106.5, 147, 101, 147, 121, 108, 129, 46, 129, 13, 121 }, skin.worn)
        worn({ 18, 105.5, 46, 110.5, 108, 110.5, 142, 105.5, 142, 118, 108, 125, 46, 125, 18, 118 }, 0xd2553f)
        worn({ 18, 108, 46, 113, 108, 113, 142, 108, 142, 111, 108, 116.5, 46, 116.5, 18, 111 }, 0xf5d3a6)
        worn({ 18, 114, 46, 119.8, 108, 119.8, 142, 114, 142, 116, 108, 122.3, 46, 122.3, 18, 116 }, 0xa83c30)
        worn({ 99, 118, 119, 118, 126 + w, 149, 120 + w, 153, 106 + w, 153, 102 + w, 149 }, skin.worn)
        worn({ 103, 120, 115.5, 120, 121.5 + w, 149, 106.5 + w, 149 }, 0xd2553f)
        worn({ 105 + w * .7, 138, 119 + w * .7, 137.5, 120 + w * .8, 141.5, 105.6 + w * .8, 142 }, 0xf5d3a6)
        R(108, 116 + bow * .85, 12.5, skin.worn)
        R(108, 116 + bow * .85, 8.7, 0xe0674e)
    end
    if is.rug then                          -- closed before him with a fold
        for _, s in ipairs({ { 0, skin.worn }, { 4, 0xc9705c } }) do
            local e, c = s[1], s[2]
            worn({ 14 + e, 100 + e, 46, 107 + e, 106, 107 + e, 146 - e, 100 + e, 154 - e, 113 + e * .4, 154 - e, 136, 6 + e, 136, 6 + e, 113 + e * .4 }, c)
            worn({ 6 + e, 134, 154 - e, 134, 134, 154 - e, 26, 154 - e }, c)
            R(26, 134 + bow * .85, 20 - e, c)
            R(134, 134 + bow * .85, 20 - e, c)
        end
        worn({ 10, 115, 46, 120, 106, 120, 150, 115, 150, 121, 106, 126, 46, 126, 10, 121 }, 0xf3d9b0)
        worn({ 10, 129, 46, 135, 106, 135, 150, 129, 150, 133, 106, 139, 46, 139, 10, 133 }, 0xe6a98a)
        worn({ 103, 111, 108, 111, 119, 150, 114, 150 }, 0x9c4f42)
    end
    moy_until = pen:count()
    return T
end

-- What he does: each (pen, g, n, eyes, act), n his step and `eyes` how they are but for a blink.
local ACTS = {}

local function under(pen, g, x, y, w) pen:e(x, y, w, 5 * g.k, g.L(0x6a3f3c), .35) end

-- His cup, its foot at (x, y) under his mouth. Its steam rises to his mouth, two curls that
-- widen and thin out.
local function mug(pen, g, T, n, x, y, sip)
    local q = g.P.m / 146
    local c, top = g.L(C.CREAM, x, y), y - 29 * q
    local from, _, mouth = top - 1.5 * q, T(66, 107)
    for d = -1, 1, 2 do
        local e, way = n / 10 + (d > 0 and 2.2 or 0), {}
        for i, v in ipairs({ 0, .34, .68, 1 }) do
            way[i] = { x + (d * (4.5 + v * 6) + sin(v * 3.6 - e * 2 * d) * 3.4 * v) * q, from - (from - mouth) * v * (d > 0 and .86 or 1) }
        end
        local z = sip and 0 or .8 + .2 * sin(e * 1.7)
        pen:way(way, 2.8 * q, 9.5 * q, 0xffffff, { .4 * z, .2 * z }, 2)
    end
    pen:e(x, y, 19 * q, 4 * q, C.INK, .3)
    pen:p({ x - 16 * q, top, x + 16 * q, top, x + 13 * q, y - 5 * q, x + 8 * q, y, x - 8 * q, y, x - 13 * q, y - 5 * q }, c)
    pen:p({ x - 15 * q, y - 18 * q, x + 15 * q, y - 18 * q, x + 14 * q, y - 11 * q, x - 14 * q, y - 11 * q }, g.L(C.VIOLET, x, y))
    pen:e(x, top, 16 * q, 4.6 * q, mix(c, 0xb9a5b8, .35))
    pen:e(x, top + .8 * q, 12.5 * q, 3 * q, g.L(0x8a4b32, x, y))
end

local QUILT = { top = 0x5b55a4, edge = 0x837cc9, folds = 0x48428a }
-- Propped on his pillow, under the blanket, breathing.
function ACTS.sleep(pen, g, n)
    local k, m = g.k, g.P.m
    local a, e, t = table.unpack(g.P.bed)
    local b = sin(n / 12 * pi) * .5 + .5
    local T = moy(pen, a + 78 * k, t + 26 * k, m, { sit = true, lean = -12, eyes = "closed", mouth = "small", bare = true, tall = .985 + b * .02 })
    local quilt = g.D and g.D.quilt or QUILT
    local c, lift, low = quilt.top, b * 2.4 * k, t + 32 * k
    local px, py = T(6, 116)
    local qx, qy = T(74, 108)
    local rx, ry = T(154, 106)
    local z = min(k, (e - 8 * k - rx) / 92)         -- his knees, less far where the bed ends sooner
    local edge = { { a - 3 * k, t + 7 * k }, { max(px, a + 12 * k), py + 2 * k }, { qx, qy - lift }, { rx, ry - lift * .5 } }
    local top = { edge[1], edge[2], edge[3], edge[4], { rx + 26 * z, t - 27 * k - lift }, { rx + 58 * z, t - 31 * k - lift },
                  { rx + 84 * z, t - 20 * k }, { e - 4 * k, t - 10 * k }, { e + 6 * k, t + 6 * k } }
    local all = {}
    for i, p in ipairs(top) do
        all[#all + 1] = p
        local after = top[i + 1]
        if after then
            local before, then_ = top[i - 1] or p, top[i + 2] or after
            all[#all + 1] = { (9 * (p[1] + after[1]) - before[1] - then_[1]) / 16, (9 * (p[2] + after[2]) - before[2] - then_[2]) / 16 }
        end
    end
    for i = 1, #all - 1, 5 do
        local at, to = {}, min(i + 5, #all)
        for j = i, to do at[#at + 1], at[#at + 2] = all[j][1], all[j][2] end
        local x = all[to][1] + (to < #all and 1.5 * k or 0)
        at[#at - 1] = x
        at[#at + 1], at[#at + 2], at[#at + 3], at[#at + 4] = x, low, all[i][1], low
        pen:p(at, c)
    end
    for _, p in ipairs(edge) do p[2] = p[2] + 5 * k end
    pen:way(edge, 13 * k, 13 * k, quilt.edge, 1, 2)
    if g.small then return end
    for _, f in ipairs({ { rx + 24 * z, t - 18 * k, 6 }, { rx + 80 * z, t - 12 * k, -5 }, { qx - 4 * k, qy + 18 * k, -5 } }) do
        local X, Y, d = f[1], f[2], f[3] * k
        pen:way({ { X, Y }, { X + d, (Y + t + 28 * k) / 2 }, { X - d * .4, t + 28 * k } }, 3 * k, 1.5 * k, quilt.folds, 1, 1)
    end
end

-- On the seat in the window, the cup before him: for a sip he bends to it, his eyes closed.
function ACTS.mug(pen, g, n, eyes, act)
    local k, u, c, z = g.k, g.P.m / 146, n % 72, n % 144
    local x, y = (g.P.bed[1] + g.P.bed[2]) / 2 + 4 * k, g.P.bed[3] + 16 * k
    local up = c > 54 and clamp(sin((c - 54) / 17 * pi) * 1.6, 0, 1) or 0
    local rise = act == "mug" and z > 106 and z < 120 and sin((z - 106) / 14 * pi) or 0         -- a yawn
    local is = { sit = true, lean = -2 * up, tall = 1 + rise * .07 - up * .1, bow = up * (act == "snow" and 5 or 11), sway = sin(n / 6 * pi),
                 scarf = act == "snow", rug = act == "watch", bare = act == "watch", lx = .6, ly = .9 }
    is.eyes = (up > .5 or rise > .3) and "closed" or eyes(act == "mug" and n % 50 < 25 and "half" or "open")
    is.mouth = rise > .4 and "o" or act ~= "mug" and "small" or "smile"
    if act ~= "mug" then is.lx, is.ly = n % 60 < 30 and 1 or .2, -.9 + n % 20 / 14 end
    mug(pen, g, moy(pen, x, y, g.P.m, is), n, x - 12 * u, y + 10 * u, up > .3)
end
ACTS.watch, ACTS.snow = ACTS.mug, ACTS.mug

-- The can: its handle, spout, rose and body, and a band on it.
local CAN = { { 3, -15, 9, -33, 31, -33, 37, -15, 31, -15, 27, -27, 13, -27, 9, -15 }, { 36, 2, 68, -26, 73, -22, 40, 16 },
              { 64, -31, 80, -20, 75, -14, 62, -25 }, { 0, -17, 40, -17, 44, 22, -4, 22 }, { 0, -17, 40, -17, 41, -10, -1, -10 } }
local CAN_IN = { C.VIOLET2, C.VIOLET, 0x8f84f0, C.VIOLET, 0x8f84f0 }
-- The can stands on a stool by the plant; he leans against it and it tips.
function ACTS.water(pen, g, n, eyes)
    local u, c, x, y = g.P.m / 146, n % 40, table.unpack(g.P.can)
    local pour = c > 6 and c < 34
    moy(pen, x, y, g.P.m, { lean = pour and 6 or c > 3 and c < 7 and -3 or 0, eyes = eyes() })
    local a, px, py = pour and .42 or 0, x + 69 * u, y - 34 * u
    local ca, sa = cos(a), sin(a)
    local function L(c0) return g.L(c0, px, py) end
    for s = 0, 1 do
        pen:p({ px + (4 + s * 32) * u, py + 2 * u, px + (10 + s * 32) * u, py + 2 * u, px + (7 + s * 40) * u, y, px + (2 + s * 40) * u, y }, L(C.WOOD3))
    end
    pen:r(px - u, py, 50 * u, 7 * u, 3 * u, L(C.CORAL))
    local function R(p, q)              -- it tips over its front edge
        p, q = p - 42, q - 22
        return px + (42 + p * ca - q * sa) * u, py + (p * sa + q * ca) * u
    end
    local function P(points, c0)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = R(points[i], points[i + 1]) end
        pen:p(at, L(c0))
    end
    for i, part in ipairs(g.D and g.D.can or CAN) do P(part, CAN_IN[i]) end
    pen:hold(5, px + 60 * u, py, pour and function()
        local sx, sy = R(77, -16)
        local ey = g.P.plant[2] - 48 * g.P.plant[3]
        for i = 0, 4 do
            local all = n / 4 * 1.3 + i / 5
            local function drop(e) pen:e(sx + (3 + i % 3 * 3) * u + e * 5 * u, sy + (ey - sy) * e * e, 1.7 * u, 4 * u, 0x9fd2f2) end
            pen:tagged(all // 1, function()
                pen:born(function() drop(0) end)
                drop(all % 1)
            end)
        end
    end)
end

-- The picture he draws: a hill in one line, then a sun; its points in shares of the paper.
local HILL = { .08, .82, .24, .74, .33, .44, .45, .16, .55, .36, .66, .3, .76, .62, .92, .8, .7, .86, .4, .86, .08, .82 }
local LINE, SUN_FROM = {}, 0
do
    local all = { table.unpack(HILL) }
    local sun = arc(.84, .26, .07, 0, 360, 8)
    for i = 1, #sun, 2 do all[#all + 1], all[#all + 2] = sun[i], .26 + (sun[i + 1] - .26) * 2.2 end
    local last = #HILL // 2 - 1
    for i = 0, #all // 2 - 2 do
        local x, y, dx, dy = all[2 * i + 1], all[2 * i + 2], all[2 * i + 3], all[2 * i + 4]
        local n = i == last and 3 or i > last and 5 or 15
        if i == last then SUN_FROM = #LINE end
        for j = 0, n - 1 do LINE[#LINE + 1] = { x + (dx - x) * j / n, y + (dy - y) * j / n } end
    end
end
local MOUTH = { 68, 100 }
-- He sits behind his desk, or a low table of his own; the sheet lies before him and is his way up,
-- the pencil is in his mouth.
function ACTS.draw(pen, g, n, eyes)
    local P0, k, u, c, done = g.P, g.k, g.P.m / 146, n % 200, n % 200 > 184
    local own = not P0.desk
    local x, y = P0.floorMoy[1] + 6 * k, P0.floorMoy[2] - 22 * u
    if not own then x, y = table.unpack(P0.sitDesk) end
    local d = own and 38 * u or 30 * k              -- the table's depth, and where its front edge is
    local t = own and y - 31 * u + d or P0.desk[3] + 2 * k
    local mx, lx, ly = x - 11 * u, x, t             -- the sheet's middle; what lights it
    if not own then lx, ly = (P0.desk[1] + P0.desk[2]) / 2, P0.desk[3] end
    local function L(c0) return g.L(c0, lx, ly) end
    local function B(a, b) return mx + (1 - 2 * a) * (42 + 8 * (1 - b)) * u, t - d * (.08 + b * .86) end
    local e = min(c, 184) * (#LINE - 1) // 184      -- as far as the line has come
    local px, py = B(LINE[e + 1][1], LINE[e + 1][2])
    if done then px, py = mx + 60 * u, t - d * .25 end
    local off = done and 0 or (px - mx) / (45 * u)
    local T = moy(pen, x, y, P0.m, { sit = true, lean = done and -2 or off * 3, eyes = eyes(done and "happy" or "open"),
                                     lx = off * .8, mouth = done and "smile" or "small", bow = done and 0 or 3, bare = true })
    pen:hold(2, x, t, own and function()
        for s = -1, 1, 2 do
            pen:p({ x + (s * 62 - 3) * u, t, x + (s * 62 + 3) * u, t, x + (s * 65 + 2) * u, t + 18 * u, x + (s * 65 - 2) * u, t + 18 * u }, L(C.WOOD3))
        end
    end)
    local lo, hi, slant = x - 72 * u, x + 72 * u, 7 * u
    if not own then lo, hi, slant = max(P0.desk[1], x - 66 * u), x + 66 * u, 9 * k end
    pen:p({ lo + slant, t - d, hi - (own and slant or 0), t - d, hi, t, lo, t }, L(0xe2ad80))
    pen:r(lo, t, hi - lo, 7 * k, 2 * k, L(C.WOOD))
    local function P(points, c0)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = B(points[i], points[i + 1]) end
        pen:p(at, L(c0))
    end
    P({ 0, 1, 1, 1, 1, 0, 0, 0 }, 0xfffdf8)
    local function stroke(from, to, every, c0)
        if to <= from then return end
        local way = {}
        for i = from, to do
            if (i - from) % every == 0 or i == to then way[#way + 1] = { B(LINE[i + 1][1], LINE[i + 1][2]) } end
        end
        pen:way(way, 2.8 * u, 2.8 * u, L(c0), 1, 1)
    end
    local cx, cy = B(.5, .5)
    pen:hold(1, cx, cy, e >= SUN_FROM and function() P({ table.unpack(HILL, 1, 16) }, 0xa9dcc4) end)
    pen:hold(6, cx, cy, function() stroke(0, min(e, SUN_FROM), 10, C.VIOLET) end)
    pen:hold(3, cx, cy, e > SUN_FROM + 3 and function() stroke(SUN_FROM + 3, e, 8, C.CORAL) end)
    local hx, hy = T(table.unpack(g.D and g.D.pencil or MOUTH))      -- the pencil, up to his mouth, or laid down
    if done then hx, hy = px + 30 * u, py - 12 * u end
    local l = sqrt((hx - px) ^ 2 + (hy - py) ^ 2)
    local ux, uy, long = (hx - px) / l, (hy - py) / l, l + (done and 12 or 3) * u
    local function Z(from, w, to, c0)
        local function at(d1, s) return px + ux * d1 - uy * s * u, py + uy * d1 + ux * s * u end
        local x1, y1 = at(from, w)
        local x2, y2 = at(to, 3.2)
        local x3, y3 = at(to, -3.2)
        local x4, y4 = at(from, -w)
        pen:p(w == 0 and { x1, y1, x2, y2, x3, y3 } or { x1, y1, x2, y2, x3, y3, x4, y4 }, L(c0))
    end
    Z(0, 0, 7 * u, 0xf3d9bd)
    Z(7 * u, 3.2, long - 6 * u, C.MUST)
    Z(long - 6 * u, 3.2, long, C.CORAL)
end

local BLOCKS, STAND = { C.VIOLET, C.CORAL, C.MUST, C.SAGE }, { 0, 2, -2, 1 }
function ACTS.blocks(pen, g, n, eyes)
    local u, x, y, c = g.P.m / 146, g.P.floorMoy[1], g.P.floorMoy[2], n % 128
    local X, z, built, e = x + 78 * u, 28 * u, min(4, c // 24), c % 24
    under(pen, g, x, y, 50 * u)
    local hop = built < 4 and e > 13 and e < 18 and sin((e - 13) / 5 * pi) * 9 or 0
    local up = e < 13 and built < 4         -- he looks up to the one on his head
    local T = moy(pen, x - 8 * u, y, g.P.m, { eyes = built == 4 and "happy" or eyes(), lx = up and .3 or 1, ly = up and -1 or .8 - built * .35,
                                              lean = hop ~= 0 and 4 or 0, lift = hop })
    under(pen, g, X + z / 2, y, 20 * u)
    local function block(a, b, i)
        pen:r(a, b - z, z, z, 3 * u, g.L(mix(BLOCKS[i], C.INK, .22), X, y))
        pen:r(a, b - z, z - 2 * u, z - 3 * u, 3 * u, g.L(BLOCKS[i], X, y))
        pen:c(a + z * .44, b - z * .58, 6 * u, g.L(mix(BLOCKS[i], 0xffffff, .45), X, y))
    end
    pen:hold(12, X, y - z, function()
        for i = 1, built do block(X + STAND[i] * u, y - (i - 1) * z, i) end
        if built == 4 then return end
        local sx, sy = T(50, 12)                -- the next one, from his head onto the others
        local f = clamp((e - 15) / 6, 0, 1)
        block(sx + (X + STAND[built + 1] * u - sx) * f, sy + (y - built * z - sy) * f * f - sin(f * pi) * 20 * u, built + 1)
    end)
end

-- Where he sits to play and to read: the armchair, or the seat in the window.
local function seat(g)
    local c = g.P.chair
    if c then return c[1] + 74 * c[3], c[2] - 62 * c[3] end
    return (g.P.bed[1] + g.P.bed[2]) / 2, g.P.bed[3] + 12 * g.k
end

-- His console from above, its middle at (a, b), the screen up to him and `lit`: a face `across` 0 to 1
-- and `down`, wider on our side, where its thickness shows and the shoulder buttons lie.
local HOP = { [0] = 0, .12, .2, .24, .2, .12, 0, 0 }
local function console(pen, g, a, b, q, lit, n)
    local W, H = 92, 34.2                   -- how long its near edge and its sides are
    local function L(c) return g.L(c, a, b) end
    local function P(points, c)             -- across, down and whether it is on the lower edge
        local at = {}
        for i = 1, #points, 3 do
            local s, t = points[i], points[i + 1]
            at[#at + 1], at[#at + 2] = a + (2 * s - 1) * (37 + 9 * t) * q, b + (33 * t - 10 + 8 * points[i + 2]) * q
        end
        pen:p(at, c)
    end
    local function box(s0, t0, s1, t1, r, c)
        local i, j = r / W, r / H
        P({ s0 + i, t0, 0, s1 - i, t0, 0, s1, t0 + j, 0, s1, t1 - j, 0, s1 - i, t1, 0, s0 + i, t1, 0, s0, t1 - j, 0, s0, t0 + j, 0 }, c)
    end
    for _, o in ipairs({ 2.8, 0 }) do       -- its outline, then its side
        local x, y, i, j = o / W, o / H, (9 + o * .6) / W, (9 + o * .6) / H
        P({ i - x, -y, 0, 1 - i + x, -y, 0, 1 + x, j - y, 0, 1 + x, 1 - j + y, 1, 1 - i + x, 1 + y, 1, i - x, 1 + y, 1, -x, 1 - j + y, 1, -x, j - y, 0 },
          L(o > 0 and C.INK or 0xd9a98c))
    end
    for e = 0, 1 do
        local function f(s) return e == 1 and 1 - s or s end
        local i, j = 9 / W, 1 - 9 / H
        P({ f(0), j, 0, f(i), 1, 0, f(.27), 1, 0, f(.27), 1, 1, f(i), 1, 1, f(0), j, 1 }, L(C.CORAL))
    end
    box(0, 0, 1, 1, 9, L(C.CREAM))
    box(.29 - 3 / W, .14 - 3 / H, .71 + 3 / W, .84 + 3 / H, 3, L(C.INK))
    box(.29, .14, .71, .84, 1, lit)
    local z = .7 * HOP[n // 2 % 8]          -- the game on it, his way up: the ground, one that jumps, a coin
    box(.29, .14, .71, .294, 0, 0x4f9c86)
    box(.5084, .308 + z, .5924, .504 + z, 0, 0x5a3f8c)
    box(.374, .525, .4244, .665, 1, 0xe0674e)
    box(.855 - 7.4 / W, .47 - 2.5 / H, .855 + 7.4 / W, .47 + 2.5 / H, .5, L(C.INK))
    box(.855 - 2.5 / W, .47 - 7.4 / H, .855 + 2.5 / W, .47 + 7.4 / H, .5, L(C.INK))
    for _, at in ipairs({ { .095, .62, C.CORAL }, { .195, .32, C.VIOLET } }) do
        pen:e(a + (2 * at[1] - 1) * (37 + 9 * at[2]) * q, b + (33 * at[2] - 10) * q, 4.3 * q, 3.7 * q, L(at[3]))
    end
end

-- His console lies before him; its screen shines on him, in tints that pass slowly into each
-- other. He plays by looking, and now and then a foot taps.
local SWAY, LOOKS, TINTS = { [0] = 0, 0, 1.5, 0, -1.5, 0 }, { [0] = -.7, 0, .6, .1 }, { [0] = 0x8ff0cf, 0xffc08a, 0xa8b6ff }
function ACTS.play(pen, g, n, eyes)
    local q, x, y = g.P.m / 146, seat(g)
    local slow, t = n // 4, n / 36 % 3
    local sway = SWAY[slow % 6] + (SWAY[(slow + 1) % 6] - SWAY[slow % 6]) * (n % 4 / 4)
    local tint = mix(TINTS[t // 1], TINTS[(t // 1 + 1) % 3], (t % 1 - .5) * 2)
    moy(pen, x, y, g.P.m, { sit = true, lean = sway, eyes = eyes(), lx = LOOKS[slow % 4], mouth = n % 60 > 44 and "o" or "small",
                            glow = { tint, g.night and .62 or (g.h > 16.8 or g.dim) and .5 or .36 }, step = n % 40 > 31 and n % 2 == 1 })
    console(pen, g, x - 12 * q, y - 24 * q, q, mix(tint, 0xffffff, .2), n)
end

-- An open book, its cover to us, and now and then a page that goes over.
function ACTS.read(pen, g, n, eyes)
    local x, y = seat(g)
    local e, q = n % 72, g.P.m / 146 * 1.05
    local T = moy(pen, x, y, g.P.m, { sit = true, eyes = eyes(), lx = e % 12 / 6 - .9, mouth = "small", tall = 1 + sin(n / 9 * pi) * .004 })
    local a, d = T(80, 142)
    local function P(points, c)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = a + points[i] * q, d + points[i + 1] * q end
        pen:p(at, g.L(c, a, d - 30 * q))
    end
    P({ -46, -38, 0, -30, 46, -38, 46, -42, 0, -35, -46, -42 }, 0xfffaf0)
    pen:hold(1, a, d - 40 * q, e > 64 and function()
        local t = (e - 64) / 8 * pi
        P({ 0, -34, 42 * cos(t), -41 - 7 * sin(t), 42 * cos(t), -38, 0, -30 }, 0xffffff)
    end)
    P({ -48, -38, 0, -30, 0, 4, -48, -4 }, 0x3f8874)
    P({ 0, -30, 48, -38, 48, -4, 0, 4 }, 0x4f9c86)
    P({ 12, -22, 36, -26, 36, -14, 12, -10 }, C.CREAM)
    pen:r(a - 1.5 * q, d - 30 * q, 3 * q, 34 * q, 0, g.L(0x2d6a5a, a, d - 30 * q))
end

function ACTS.records(pen, g, n)
    local a, d, q = table.unpack(g.P.crate)
    local one = n / 2
    moy(pen, g.P.floorMoy[1], g.P.floorMoy[2], g.P.m, { sit = true, lean = sin(one / 4 * pi) * 2.4,
        eyes = one % 30 < 20 and "closed" or "open", ly = .2, step = n // 2 % 4 == 1 })
    pen:turning(a + 34 * q, d - 61 * q, 6 / 29, 24.75, function(back)
        local turn = (n % 160 * 24.75 - back) * pi / 180
        for s = 0, 1 do
            local at = {}
            for i, f in ipairs({ { .42, 0 }, { .96, -.16 }, { .96, .16 } }) do
                local t = turn + s * pi + f[2]
                at[2 * i - 1], at[2 * i] = a + 34 * q + cos(t) * 29 * f[1] * q, d - 61 * q + sin(t) * 6 * f[1] * q
            end
            pen:p(at, 0x6b659a, .8)
        end
    end)
    pen:hold(3, a + 40 * q, d - 80 * q, one % 28 < 14 and function()        -- a note
        local e = one % 14 / 14
        local X, Y = a + (40 + e * 18 + sin(e * 9) * 4) * q, d - (72 + e * 44) * q
        pen:e(X, Y, 4 * q, 3.1 * q, 0xffd98c, 1 - e)
        pen:r(X + 2.6 * q, Y - 15 * q, 1.6 * q, 15 * q, 0, 0xffd98c, 1 - e)
        pen:p({ X + 2.6 * q, Y - 15 * q, X + 10 * q, Y - 11 * q, X + 10 * q, Y - 7.5 * q, X + 2.6 * q, Y - 11 * q }, 0xffd98c, 1 - e)
    end)
end

function MOY.draw(pen, o, g)
    local n = o.step
    local blink = n % 37 == 5 or n % 37 == 21 and n % 3 == 0
    local function eyes(e) return blink and (e or "open") == "open" and "blink" or e or "open" end
    skin = g.skin or SKIN
    local ink = g.D and g.D.line
    if ink then pen:hold_back() end
    ACTS[o.act](pen, g, n, eyes, o.act)
    if ink then DRESS.lined(pen, g, o.act, moy_until) end
end
