-- Moy in his room (room.lua), after docs/design/moy_island_characters/moy.svg: its numbers and
-- colours, his corners circles, so that he can lean and stretch. He has no arms: things rest on
-- his step, against his front edge or before him.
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
    if WEATHER.wet[sky] and hour >= 13 and hour < 17.5 then return "watch" end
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
local function bow(x, y, r, t, a, b)    -- a short bow in two halves: a closed eye, a small mouth
    local m = (a + b) / 2
    return arc(x, y, r - t, m + 3, a, 3, arc(x, y, r, a, m + 3, 3)), arc(x, y, r - t, b, m - 3, 3, arc(x, y, r, m - 3, b, 3))
end

local BLACK, BODY, STEP, WHITE = 0x000000, 0x83769c, 0x7e2553, 0xfff1e8

-- x: his middle, y: where his soles are, h: his height standing. How he is, all of it optional:
-- sit; lean, in degrees; tall, 1 as drawn; eyes open, half, closed, blink or happy; lx, ly, where
-- he looks; mouth smile, small or o; bare, no boots; scarf; rug, a blanket round him; lift; step, a
-- boot raised. Answers the way from his own numbers to the picture's.
local function moy(pen, x, y, h, is)
    local k, a, tall = h / 146, (is.lean or 0) * pi / 180, is.tall or 1
    local ca, sa, drop, wide, lift = cos(a), sin(a), is.sit and 13 or 0, 1 / sqrt(tall), is.lift or 0
    local function T(u, v)
        local X, Y = (u - 80) * k * wide, (v + drop - 156.5) * k * tall
        return x + X * ca - Y * sa, y - lift * k + X * sa + Y * ca
    end
    local function P(points, c)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = T(points[i], points[i + 1]) end
        pen:p(at, c)
    end
    local function R(u, v, r, c)
        local X, Y = T(u, v)
        pen:c(X, Y, r * k, c)
    end
    local function boots()
        if is.bare then return end
        for _, f in ipairs({ 27, 87 }) do
            local up = is.step and f == 87 and 5 or 0
            local function boot(u, v, w, t, q, c)
                pen:r(x + (u - 80) * k, y - lift * k + (v - up - 156.5) * k, w * k, t * k, q * k, c)
            end
            boot(f - 3.5, 127.5, 41, 29, 12.5, BLACK)
            boot(f + 3.5, 134.5, 27, 15, 5.5, STEP)
        end
    end
    -- his outline and his body: straight sides as polygons, corners as circles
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
    P({ 19, 110, 141, 110, 141, 117, 127, 131, 33, 131, 19, 117 }, STEP)
    R(33, 117, 14, STEP)
    R(127, 117, 14, STEP)
    shell(-4, 118, BODY)
    P(eight(28, 28, 22, 10, 5), 0xc2c3c7)
    local eyes, lx, ly = is.eyes or "open", is.lx or 1, is.ly or 1
    local q = eyes == "half" and 10 or 0
    for _, e in ipairs({ 40, 72 }) do
        if eyes == "closed" or eyes == "happy" then
            local one, two
            if eyes == "closed" then one, two = bow(e + 10.5, 64, 10.5, 4.5, 15, 165)
            else one, two = bow(e + 10.5, 76, 11, 4.5, 195, 345) end
            P(one, BLACK)
            P(two, BLACK)
        elseif eyes == "blink" then
            P(eight(e, 68, 21, 5, 2.5), BLACK)
            pen:hold(1, T(82, 68))
        else
            P(eight(e, 58 + q, 21, 22 - q, 5), WHITE)
            P(eight(e + 5.5 + 4.7 * lx, 63.5 + 4.5 * ly + (q > 0 and 1 or 0), 10, q > 0 and 9 or 11, 2), BLACK)
        end
    end
    local mouth = is.mouth or "smile"
    if is.scarf then
        P(eight(103, 98, 22, 46, 4), 0xa83f33)
        P({ 103, 131, 125, 131, 125, 136, 103, 136 }, 0xf0c9a0)
        P(eight(9, 84, 142, 25, 13), 0xc8503f)
        for _, u in ipairs({ 30, 58, 86, 126 }) do P({ u, 84, u + 9, 84, u + 4, 109, u - 5, 109 }, 0xf0c9a0) end
    elseif mouth == "smile" then
        for s = 0, 1 do
            local at = {}
            for i = 0, 3 do
                local t = clamp((s + i / 3) / 2 + (s == 1 and -.01 or .01), 0, 1)
                local px, py, d = 46 + 40 * t, 94 + 34 * t * (1 - t), 34 * (1 - 2 * t) / 40
                local n = sqrt(1 + d * d)
                at[2 * i + 1], at[2 * i + 2] = px + d / n * 3.2, py - 3.2 / n
                at[15 - 2 * i], at[16 - 2 * i] = px - d / n * 3.2, py + 3.2 / n
            end
            P(at, BLACK)
        end
    elseif mouth == "small" then
        local one, two = bow(66, 92, 11, 5.5, 15, 165)
        P(one, BLACK)
        P(two, BLACK)
    else
        P(eight(58, 90, 16, 19, 8), BLACK)
        P(eight(62, 95, 8, 10, 4), STEP)
    end
    if is.rug then
        P({ 9, 100, 60, 111, 104, 109, 151, 96, 160, 138, 148, 150, 12, 150, 0, 138 }, 0xc9705c)
        P({ 6, 114, 60, 124, 104, 122, 154, 110, 156, 118, 104, 130, 60, 132, 5, 122 }, 0xf3d9b0)
        P({ 2, 132, 80, 139, 158, 130, 159, 135, 80, 144, 2, 137 }, 0xe6a98a)
    end
    if is.sit then boots() end
    return T
end

-- What he does: each (pen, g, n, eyes, act), n his step and `eyes` how they are but for a blink.
local ACTS = {}

local function under(pen, g, x, y, w) pen:e(x, y, w, 5 * g.k, g.L(0x6a3f3c), .35) end

local function mug(pen, g, n, x, y)
    local q = g.P.m / 146
    local red = g.L(C.CORAL, x, y)
    pen:c(x + 13 * q, y - 13 * q, 8.5 * q, red)
    pen:c(x + 13 * q, y - 13 * q, 4.4 * q, BODY)
    pen:r(x - 13 * q, y - 27 * q, 26 * q, 27 * q, 5 * q, red)
    pen:r(x - 13 * q, y - 18 * q, 26 * q, 6 * q, 0, g.L(C.CREAM, x, y))
    for i = 0, 1 do                         -- its steam
        local e = (n / 8 + i * .5) % 1
        local h, X, w = 30 * q * (1 + e), x + (i == 1 and 5 or -4) * q, sin((n / 4 + i) * 1.57) * 3 * q
        pen:way({ { X, y - h }, { X + 4 * q + w, y - h - 9 * q }, { X - 3 * q + w, y - h - 19 * q }, { X + 2 * q, y - h - 28 * q } },
                3.6 * q, 1.2 * q, 0xffffff, .75 * (1 - e), 2)
    end
end

-- Propped on his pillow, under the blanket, breathing.
function ACTS.sleep(pen, g, n)
    local k, m = g.k, g.P.m
    local a, e, t = table.unpack(g.P.bed)
    local b = sin(n // 4 / 3 * pi) * .5 + .5
    local T = moy(pen, a + 78 * k, t + 26 * k, m, { sit = true, lean = -12, eyes = "closed", mouth = "small", bare = true, tall = .985 + b * .02 })
    local c, lift, low = 0x5b55a4, b * 2.4 * k, t + 32 * k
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
    pen:way(edge, 13 * k, 13 * k, 0x837cc9, 1, 2)
    if g.small then return end
    for _, f in ipairs({ { rx + 24 * z, t - 18 * k, 6 }, { rx + 80 * z, t - 12 * k, -5 }, { qx - 4 * k, qy + 18 * k, -5 } }) do
        local X, Y, d = f[1], f[2], f[3] * k
        pen:way({ { X, Y }, { X + d, (Y + t + 28 * k) / 2 }, { X - d * .4, t + 28 * k } }, 3 * k, 1.5 * k, 0x48428a, 1, 1)
    end
end

-- On the seat in the window, a mug beside him.
function ACTS.mug(pen, g, n, eyes, act)
    local k = g.k
    local x, y = (g.P.bed[1] + g.P.bed[2]) / 2 + 4 * k, g.P.bed[3] + 16 * k
    local rise = act == "mug" and n % 96 > 84 and sin((n % 96 - 84) / 12 * pi) or 0     -- a yawn
    local is = { sit = true, tall = 1 + rise * .07, scarf = act == "snow", rug = act == "watch", bare = act == "watch" }
    is.eyes = rise > .3 and "closed" or eyes(act == "mug" and n % 50 < 25 and "half" or "open")
    is.mouth = rise > .4 and "o" or act == "watch" and "small" or "smile"
    if act == "mug" then is.ly = .4 else is.lx, is.ly = n % 60 < 30 and 1 or .2, -.9 + n % 20 / 14 end
    local T = moy(pen, x, y, g.P.m, is)
    mug(pen, g, n, T(126, 51))
end
ACTS.watch, ACTS.snow = ACTS.mug, ACTS.mug

function ACTS.water(pen, g, n, eyes)
    local u, c = g.P.m / 146, n % 40
    local pour = c > 6 and c < 34
    local T = moy(pen, g.P.can[1], g.P.can[2], g.P.m, { lean = pour and 5 or 1, eyes = eyes() })
    local a, px, py = pour and .42 or .1, T(141, 84)
    local ca, sa = cos(a), sin(a)
    local function R(p, q) return px + (p * ca - q * sa) * u, py + (p * sa + q * ca) * u end
    local function P(points, c0)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = R(points[i], points[i + 1]) end
        pen:p(at, g.L(c0, px, py))
    end
    P({ 3, -15, 9, -33, 31, -33, 37, -15, 31, -15, 27, -27, 13, -27, 9, -15 }, C.VIOLET2)
    P({ 36, 2, 68, -26, 73, -22, 40, 16 }, C.VIOLET)
    P({ 64, -31, 80, -20, 75, -14, 62, -25 }, 0x8f84f0)
    P({ 0, -17, 40, -17, 44, 22, -4, 22 }, C.VIOLET)
    P({ 0, -17, 40, -17, 41, -10, -1, -10 }, 0x8f84f0)
    pen:hold(5, px + 60 * u, py, pour and function()
        local sx, sy = R(77, -16)
        local ey = g.P.plant[2] - 48 * g.P.plant[3]
        for i = 0, 4 do
            local e = (n / 4 * 1.3 + i / 5) % 1
            pen:e(sx + (3 + i % 3 * 3) * u + e * 7 * u, sy + (ey - sy) * e * e, 1.7 * u, 4 * u, 0x9fd2f2)
        end
    end)
end

-- The picture he draws: a hill in one line, then a sun; its points in shares of the paper.
local HILL = { .1, .78, .24, .74, .33, .5, .45, .28, .55, .42, .66, .36, .76, .62, .9, .76, .7, .8, .4, .8, .1, .78 }
local LINE, SUN_FROM = {}, 0
do
    local all = { table.unpack(HILL) }
    local sun = arc(.8, .2, .09, 0, 360, 8)
    for i = 1, #sun, 2 do all[#all + 1], all[#all + 2] = sun[i], .2 + (sun[i + 1] - .2) * 1.2 end
    local last = #HILL // 2 - 1
    for i = 0, #all // 2 - 2 do
        local x, y, dx, dy = all[2 * i + 1], all[2 * i + 2], all[2 * i + 3], all[2 * i + 4]
        local n = i == last and 3 or i > last and 5 or 15
        if i == last then SUN_FROM = #LINE end
        for j = 0, n - 1 do LINE[#LINE + 1] = { x + (dx - x) * j / n, y + (dy - y) * j / n } end
    end
end
function ACTS.draw(pen, g, n, eyes)
    local P0, c = g.P, n % 200                      -- at his desk, or on a board that stands before him
    local k, at, x0, y0 = g.k, P0.sitDesk
    if P0.desk then x0, y0 = P0.desk[1], P0.desk[3]
    else k, at, x0, y0 = P0.m / 146 * 1.3, P0.floorMoy, P0.board[1], P0.board[2] end
    local T = moy(pen, at[1], at[2], P0.m, { sit = true, lean = 3, eyes = eyes(c > 184 and "happy" or "open") })
    local function B(a, b) return x0 + (14 + a * 58 + (1 - b) * 12) * k, y0 + (-4 - (1 - b) * 46) * k end
    local function P(points, c0)
        local at = {}
        for i = 1, #points, 2 do at[i], at[i + 1] = B(points[i], points[i + 1]) end
        pen:p(at, g.L(c0, x0, y0))
    end
    for _, leg in ipairs(P0.desk and {} or { { .12, -.8 }, { .88, 4 } }) do
        local x, y = B(leg[1], 1)
        local to = x + leg[2] * k
        pen:p({ x - 1.6 * k, y - 2 * k, x + 1.6 * k, y - 2 * k, to + 1.6 * k, at[2], to - 1.6 * k, at[2] }, g.L(C.WOOD3, x0, y0))
    end
    P({ -.06, 1.03, 1.06, 1.03, 1.06, -.05, -.06, -.05 }, C.WOOD2)
    P({ 0, 1, 1, 1, 1, 0, 0, 0 }, 0xfffdf8)
    local e = min(c, 184) * (#LINE - 1) // 184          -- as far as the line has come
    local function stroke(from, to, every, c0)
        if to <= from then return end
        local way = {}
        for i = from, to do
            if (i - from) % every == 0 or i == to then
                local X, Y = B(LINE[i + 1][1], LINE[i + 1][2])
                way[#way + 1] = { X, Y }
            end
        end
        pen:way(way, 2.6 * k, 2.6 * k, g.L(c0, x0, y0), 1, 1)
    end
    local mx, my = B(.5, .5)
    pen:hold(1, mx, my, e >= SUN_FROM and function() P({ table.unpack(HILL, 1, 16) }, 0xa9dcc4) end)
    pen:hold(6, mx, my, function() stroke(0, min(e, SUN_FROM), 10, C.VIOLET) end)
    pen:hold(3, mx, my, e > SUN_FROM + 3 and function() stroke(SUN_FROM + 3, e, 8, C.CORAL) end)
    local px, py = B(LINE[e + 1][1], LINE[e + 1][2])    -- his pencil, up to his front edge
    local hx, hy = T(147, 78)
    local l = sqrt((hx - px) ^ 2 + (hy - py) ^ 2)
    local ux, uy = (hx - px) / l, (hy - py) / l
    local function Z(from, w, to, c0)
        local function at(d, s) return px + ux * d * k - uy * s * k, py + uy * d * k + ux * s * k end
        local x1, y1 = at(from, w)
        local x2, y2 = at(to, 2.6)
        local x3, y3 = at(to, -2.6)
        local x4, y4 = at(from, -w)
        pen:p(w == 0 and { x1, y1, x2, y2, x3, y3 } or { x1, y1, x2, y2, x3, y3, x4, y4 }, g.L(c0, x0, y0))
    end
    Z(0, 0, 7, 0xf3d9bd)
    Z(7, 2.6, 40, C.MUST)
    Z(40, 2.6, 46, C.CORAL)
end

local BLOCKS, STAND = { C.VIOLET, C.CORAL, C.MUST, C.SAGE }, { 0, 2, -2, 1 }
function ACTS.blocks(pen, g, n, eyes)
    local u, x, y, c = g.P.m / 146, g.P.floorMoy[1], g.P.floorMoy[2], n % 128
    local X, z, built, e = x + 78 * u, 28 * u, min(4, c // 24), c % 24
    under(pen, g, x, y, 50 * u)
    local hop = built < 4 and e > 13 and e < 18 and sin((e - 13) / 5 * pi) * 9 or 0
    local T = moy(pen, x - 8 * u, y, g.P.m, { eyes = built == 4 and "happy" or eyes(), ly = .8 - built * .35, lean = hop ~= 0 and 4 or 0, lift = hop })
    under(pen, g, X + z / 2, y, 20 * u)
    local function block(a, b, i)
        pen:r(a, b - z, z, z, 3 * u, g.L(mix(BLOCKS[i], C.INK, .22), X, y))
        pen:r(a, b - z, z - 2 * u, z - 3 * u, 3 * u, g.L(BLOCKS[i], X, y))
        pen:c(a + z * .44, b - z * .58, 6 * u, g.L(mix(BLOCKS[i], 0xffffff, .45), X, y))
    end
    pen:hold(12, X, y - z, function()
        for i = 1, built do block(X + STAND[i] * u, y - (i - 1) * z, i) end
        if built == 4 then return end
        local sx, sy = T(114, 51)               -- the next one, from his step onto the others
        local f = clamp((e - 15) / 6, 0, 1)
        block(sx + (X + STAND[built + 1] * u - sx) * f, sy + (y - built * z - sy) * f * f - sin(f * pi) * 24 * u, built + 1)
    end)
end

-- Where he sits to play and to read: the armchair, or the seat in the window.
local function seat(g)
    local c = g.P.chair
    if c then return c[1] + 74 * c[3], c[2] - 62 * c[3] end
    return (g.P.bed[1] + g.P.bed[2]) / 2, g.P.bed[3] + 12 * g.k
end

local SWAY = { [0] = 0, 0, 1.5, 0, -1.5, 0 }
function ACTS.play(pen, g, n, eyes)
    local q, x, y = g.P.m / 146, seat(g)
    local T = moy(pen, x, y, g.P.m, { sit = true, lean = SWAY[n // 2 % 6], eyes = eyes(), lx = .6, mouth = n % 60 > 44 and "o" or "small" })
    local a, b = T(84, 135)
    local function R(X, Y, w, h, r, c) pen:r(a + X * q, b + Y * q, w * q, h * q, r, c) end
    local ink = g.L(C.INK, a, b)
    R(-38, -22, 80, 42, 9 * q, ink)
    R(-36, -21, 76, 37, 8 * q, g.L(C.CREAM, a, b))
    R(-18, -16, 40, 27, 3 * q, 0x3a34a8)
    R(-18, 4, 40, 7, 0, 0x7fd0b0)
    R(-6, -3 - (n % 16 < 8 and (4 - math.abs(n % 8 - 4)) * 2.4 or 0), 7, 7, 1, 0xfff1e8)
    R(20 - n * 3 % 36, -1, 5, 5, 0, 0xff9a7a)
    R(-32, -5, 10, 3.4, 1, ink)
    R(-28.7, -8.3, 3.4, 10, 1, ink)
    pen:c(a + 30 * q, b - 6 * q + (n % 8 == 0 and 1 or 0), 3.6 * q, g.L(C.CORAL, a, b))
    pen:c(a + 34 * q, b + 4 * q, 3.6 * q, g.L(C.VIOLET, a, b))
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
    local one, two = n // 2, (n + 1) // 2           -- he and the record take turns
    moy(pen, g.P.floorMoy[1], g.P.floorMoy[2], g.P.m, { sit = true, lean = sin(one / 4 * pi) * 2.4,
        eyes = one % 30 < 20 and "closed" or "open", ly = .2, step = one % 4 == 1 })
    local turn = two / 4 * 2 * pi * .55
    for s = 0, 1 do
        local at = {}
        for i, f in ipairs({ { .42, 0 }, { .96, -.16 }, { .96, .16 } }) do
            local t = turn + s * pi + f[2]
            at[2 * i - 1], at[2 * i] = a + 34 * q + cos(t) * 29 * f[1] * q, d - 61 * q + sin(t) * 6 * f[1] * q
        end
        pen:p(at, 0x6b659a, .8)
    end
    pen:hold(3, a + 40 * q, d - 80 * q, two % 28 < 14 and function()        -- a note
        local e = two % 14 / 14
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
    ACTS[o.act](pen, g, n, eyes, o.act)
end
