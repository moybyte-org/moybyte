-- Moy's room, the picture behind Home's clock in the console's own theme (scene.lua's PICTURES): a
-- wall the words stand on, a window with the day's weather (weather.lua) and Moy, who does another
-- thing at every hour (moy.lua). The room and what moves in it are texts of their own, so a step
-- writes the glass or Moy again and nothing else, four times a second; he is on his way from each pose to
-- the next all that time (PEN.ease).

local exp, sin, floor = math.exp, math.sin, math.floor
local mix, clamp = PEN.mix, PEN.clamp
local C = PEN.colours

-- The light by the hour of the sun: each colour is given at these hours and runs between them. At 7, as
-- it rises, and at 20, as it sets, the wall goes over from dark to pale and back, and the words' ink with it.
local HOURS = { 0, 5, 6.2, 6.99, 7, 8.5, 12, 15.5, 17.6, 19.99, 20, 22.4, 22.6, 24 }
local DAWN, DUSK = 7, 20
local TONES = {
    wall = { 0x191c40, 0x191c40, 0x2c2653, 0x3a2d5c, 0xf1dfe6, 0xf1e7f1, 0xebe6f7, 0xf7e9dd, 0xf2cdb8, 0xd3abc0, 0x34274f, 0x33264e, 0x1a1d42, 0x191c40 },
    wall2 = { 0x20244c, 0x20244c, 0x3d3061, 0x4a3664, 0xf7e2dc, 0xfaeee6, 0xf7f1ee, 0xfbecd8, 0xf6d3ae, 0xdcb0b4, 0x443055, 0x423054, 0x21254e, 0x20244c },
    tint = { 0x4d5596, 0x4d5596, 0x7d6ea6, 0xa184ae, 0xf3dadb, 0xfff1e6, 0xfffdfa, 0xfff0da, 0xf6cfae, 0xc79bae, 0x8a749c, 0x867199, 0x4f5798, 0x4d5596 },
    top = { 0x10153f, 0x141a48, 0x3c3d86, 0x6f6cba, 0x8f94dc, 0x93b8f0, 0x86b4f2, 0x94b6ec, 0x8d86d0, 0x4b4496, 0x38367f, 0x151a48, 0x141945, 0x10153f },
    low = { 0x2f3a7c, 0x343c80, 0xc27a92, 0xf7ad92, 0xffc6a0, 0xfbe6d6, 0xdcebfb, 0xfce3c0, 0xffb27c, 0xc9708e, 0x7d4f8c, 0x303a7c, 0x2f3a7c, 0x2f3a7c },
    far = { 0x232b62, 0x252c64, 0x6a4f86, 0xa8708f, 0xc08fa8, 0xa9b1dc, 0x9db1e0, 0xb8a9c8, 0xa86f94, 0x5a4386, 0x3a3270, 0x232a60, 0x222a60, 0x232b62 },
}
local function tone(name, h)
    local i = 1
    while h > HOURS[i + 1] do i = i + 1 end
    return mix(TONES[name][i], TONES[name][i + 1], (h - HOURS[i]) / (HOURS[i + 1] - HOURS[i]))
end
local function times(c, light)
    local out = 0
    for s = 16, 0, -8 do out = out << 8 | floor((c >> s & 255) * (light >> s & 255) / 255 + .5) end
    return out
end

-- Where everything stands, in the plan's own pixels, w x h of them: k its size against the first,
-- m Moy's height, floor its edge. `win` x, y, w, h; `bed`, `desk` and `shelf` left, right, top (and
-- foot); the rest x, foot and size; a piece may be missing. `small` leaves out what is too small to
-- see, `tight` keeps the lamp's light narrow and `blow` how far the left curtain goes in the wind.
--
-- A wider surface has more wall between the pieces: `goes` is the share of it that each moves by,
-- `rest` that of the others. `free` is where the wall is bare from the ceiling down for Home's
-- words: left, right, foot, and the shares its two sides move by.
local PLANS = {
    { name = "upright", w = 800, h = 545, k = 1, m = 112, floor = 452, win = { 322, 84, 258, 214 }, bed = { 350, 610, 374, 478 },
      desk = { 92, 286, 504, 536 }, sitDesk = { 142, 500 }, plant = { 326, 532, .84 },
      can = { 208, 538 }, rug = { 480, 514, 150, 25 }, floorMoy = { 436, 528 }, crate = { 532, 526, 1 },
      chair = { 640, 522, 1 }, lamp = { 628, 508, 246 }, shelf = { 628, 786, 226 },
      pics = { { 642, 88, 54, 62 }, { 712, 78, 62, 48 } },
      rest = 1, goes = { desk = 0, sitDesk = 0 }, free = { { 0, 245, 398, 0, 1 } } },
    { name = "long", w = 1024, h = 272, k = .74, m = 94, floor = 229, blow = .3, win = { 236, 66, 272, 104 }, bed = { 246, 502, 194, 242 },
      desk = { 604, 752, 244, 267 }, sitDesk = { 640, 243 }, plant = { 548, 266, .58 },
      can = { 446, 268 }, rug = { 398, 255, 116, 13 }, floorMoy = { 392, 265 }, crate = { 256, 263, .74 },
      chair = { 880, 264, .8 }, lamp = { 850, 254, 146 }, shelf = { 884, 1012, 104 }, pics = { { 770, 72, 42, 50 } },
      rest = .38, goes = { desk = .6, sitDesk = .6, chair = 1, lamp = 1, shelf = 1, pics = 1 },
      free = { { 0, 203, 222, 0, .38 }, { 550, 764, 158, .38, 1 } } },
    -- the window's corner, for narrow places: no desk there, he draws at a low table of his own
    { name = "corner", w = 800, h = 558, k = .96, m = 118, floor = 481, blow = .3, win = { 474, 99, 222, 214 }, bed = { 458, 712, 400, 502 },
      plant = { 732, 552, .8 }, can = { 611, 553 }, rug = { 572, 535, 136, 19 },
      floorMoy = { 500, 548 }, crate = { 590, 547, .92 }, lamp = { 752, 528, 250 }, pics = { { 738, 105, 46, 56 } },
      rest = 1, goes = {}, free = { { 0, 432, 473, 0, 1 } } },
    { name = "far corner", w = 1024, h = 322, k = .64, m = 90, floor = 308, blow = .3, tight = true, win = { 846, 108, 134, 116 },
      bed = { 832, 996, 250, 308 }, plant = { 980, 319, .48 }, can = { 889, 320 },
      rug = { 912, 314, 84, 6 }, floorMoy = { 856, 319 }, crate = { 912, 318, .62 }, lamp = { 482, 314, 176 }, pics = {},
      rest = 1, goes = { lamp = .5 }, free = { { 0, 438, 300, 0, .5 }, { 526, 807, 300, .5, 1 }, { 526, 824, 220, .5, 1 } } },
    { name = "small long", w = 480, h = 157, k = .38, m = 44, floor = 144, blow = 0, tight = true, small = true, win = { 388, 62, 72, 40 },
      bed = { 380, 468, 113, 146 }, plant = { 463, 156, .28 }, can = { 418, 156 },
      rug = { 422, 152, 44, 3 }, floorMoy = { 396, 155 }, crate = { 425, 154, .36 }, lamp = { 222, 151, 88 }, pics = {},
      rest = 1, goes = { lamp = .5 }, free = { { 0, 202, 142, 0, .5 }, { 238, 368, 142, .5, 1 } } },
    { name = "small upright", w = 320, h = 236, k = .44, m = 54, floor = 199, blow = .3, tight = true, small = true, win = { 212, 71, 72, 64 },
      bed = { 202, 290, 162, 204 }, plant = { 302, 231, .34 }, can = { 247, 233 },
      rug = { 252, 225, 50, 5 }, floorMoy = { 224, 230 }, crate = { 256, 229, .42 }, lamp = { 305, 207, 122 }, pics = {},
      rest = 1, goes = {}, free = { { 0, 194, 197, 0, 1 } } },
    { name = "small corner", w = 320, h = 184, k = .4, m = 48, floor = 146, blow = .3, tight = true, small = true, win = { 208, 51, 76, 44 },
      bed = { 198, 288, 115, 151 }, plant = { 302, 179, .3 }, can = { 253, 180 },
      rug = { 250, 173, 48, 6 }, floorMoy = { 219, 177 }, crate = { 250, 176, .38 }, lamp = { 304, 156, 92 }, pics = {},
      rest = 1, goes = {}, free = { { 0, 190, 143, 0, 1 } } },
}
local SMALL = 480 * 240             -- a surface of fewer pixels has the plans that are `small`
local SPANS = { bed = 2, desk = 2, shelf = 2 }          -- the pieces that name a left and a right
local FOOT = { bed = { 3, 4 }, desk = { 3, 4 }, shelf = { 3 } }         -- where a piece names a height; else its second

-- Plan `P` on a surface of W x H of its pixels, both at least its own.
local function spread(P, W, H)
    local dx, dy = W - P.w, H - P.h
    local function moved(v, name)
        local at, by = { table.unpack(v) }, dx * (P.goes[name] or P.rest)
        for i = 1, SPANS[name] or 1 do at[i] = at[i] + by end
        for _, i in ipairs(FOOT[name] or { 2 }) do at[i] = at[i] + dy end
        return at
    end
    local out = {}
    for name, v in pairs(P) do out[name] = type(v) == "table" and name ~= "pics" and name ~= "goes" and name ~= "free" and moved(v, name) or v end
    out.w, out.h, out.floor, out.pics = W, H, P.floor + dy, {}
    for i, p in ipairs(P.pics) do out.pics[i] = moved(p, "pics") end
    return out
end

-- The first plan that stands clear of all `words`, { left, right, foot } in the surface's pixels,
-- as large as it does, or nil.
local function plan_for(w, h, words)
    for _, P in ipairs(PLANS) do
        for step = 0, (P.small or false) == (w * h < SMALL) and 6 or -1 do
            local s = math.min(w / P.w, h / P.h) * (1 - step * .04)
            local W, H = w / s, h / s
            local ok = W <= P.w * 1.5 and H <= P.h * 1.5
            for _, at in ipairs(words) do
                local bare = false
                for _, f in ipairs(P.free) do
                    bare = bare or at[1] / s >= f[1] + (W - P.w) * f[4] and at[2] / s <= f[2] + (W - P.w) * f[5]
                                   and at[3] / s <= f[3] + H - P.h
                end
                ok = ok and bare
            end
            if ok then return spread(P, W, H) end
        end
    end
end

-- The light on everything. g.L(c, x, y): colour c at that place: near the lamp warmer and brighter,
-- by night at the window a little of the moon.
local function light_of(P, o)
    local h, W, k = o.hour, WEATHER.kinds[o.sky], P.k
    local night = h < DAWN or h >= DUSK
    local g = { P = P, h = h, night = night, small = P.small, k = k, flash = WEATHER.flash(o) }
    local function under(c, t, more) return t and mix(c, t[night and 2 or 1], t[3] * (more or 1)) or c end
    local function sky(name, i)
        local c = tone(name, h)
        if W.sky then c = mix(c, W.sky[(night and 2 or 0) + i], W.sky[5]) end
        return c
    end
    g.wall, g.wall2 = under(tone("wall", h), W.wall), under(tone("wall2", h), W.wall, .92)
    g.top, g.low, g.far = sky("top", 1), sky("low", 2), under(tone("far", h), W.far)
    g.lit = o.act ~= "sleep" and (h >= 16.8 or night or W.dim)      -- (he puts it out)
    g.dim = W.dim
    g.lamp = not (o.lamp and g.lit) and 0 or (night or W.dim) and 1 or clamp((h - 16.8) / 2.4, .25, 1)
    local tint, lx, ly = under(tone("tint", h), W.tint), P.lamp[1], P.lamp[2] - P.lamp[3] * .82
    local wx, wy = P.win[1] + P.win[3] / 2, P.win[2] + P.win[4]
    local warm = g.lamp * (night and .92 or W.dim and .85 or .6)
    local moon = night and g.lamp == 0 and not W.wall and (h > 5 and h < 7 and 0xf0b9b0 or 0x8d9ae0)
    function g.L(c, x, y)
        local t = tint
        if warm > 0 and x then
            t = mix(t, 0xffe2b4, exp(-((x - lx) ^ 2 + ((y - ly) * .8) ^ 2) / (290 * k) ^ 2) * warm)
        elseif moon and x then
            t = mix(t, moon, exp(-((x - wx) ^ 2 + (y - wy) ^ 2) / (240 * k) ^ 2) * .5)
        end
        local v = times(c, t)
        if not night then return v end
        return g.lamp > 0 and mix(v, 0x6a3f66, .1) or mix(v, 0x3a3f7c, .3)
    end
    g.sun = clamp((h - 6.4) / 13, 0, 1)
    if o.D then
        g.D = o.D
        DRESS.light(g, o)
    end
    return g
end

-- -- the room, a part after the other: each (pen, o, g) ------------------------------------------

-- The wall, laid round the window, the lamp's light on it, and the floor.
local function walls(pen, o, g)
    local P, k, L = g.P, g.k, g.L
    local W, H, fy = P.w, P.h, P.floor
    local x, y, w, h = table.unpack(P.win)
    local function wall(Y) return mix(g.wall, g.wall2, Y / fy) end
    pen:r(0, 0, W, y + 1, 0, { wall(0), wall(y) })             -- a pixel into each other: no seam
    pen:r(0, y, x, h + 1, 0, { wall(y), wall(y + h) })
    pen:r(x + w, y, W - x - w, h + 1, 0, { wall(y), wall(y + h) })
    pen:r(0, y + h, W, fy - y - h, 0, { wall(y + h), wall(fy) })
    if g.D then
        if g.lamp > 0 then
            local a, d, t = table.unpack(P.lamp)
            local q = g.small and .62 * k or k
            local lo = d - t + 42 * q
            local v, c, A = (fy - lo) * .5, 0xfff0b8, g.night and .75 or .55
            pen:p({ a - 33 * q, lo, a + 33 * q, lo, a + 33 * q + v * (P.tight and .3 or 1), fy, a - 33 * q - v * (P.tight and .3 or g.small and .4 or .75), fy },
                  g.shine or { mix(wall(lo), c, A), mix(wall(fy), c, A * .35) })
        end
        return DRESS.piece(pen, g, "floor", 0, fy, W, H - fy, k)
    end
    if g.lamp > 0 then                          -- down in two cones, up in one; none of it on the glass
        local a, d, t = table.unpack(P.lamp)
        local q = g.small and .62 * k or k
        local c, A = g.night and 0xffa878 or 0xffe39a, (g.night and .17 or g.dim and .42 or .3) * g.lamp
        local lo, hi = d - t + 42 * q, d - t
        local v, tight = (fy - lo) * .5, P.tight        -- how much wider they are at the floor
        pen:p({ a - 33 * q, lo, a + 33 * q, lo, a + 33 * q + v * (tight and .3 or 1), fy,
                a - 33 * q - v * (tight and .3 or g.small and .4 or .75), fy },
              { mix(wall(lo), c, A * .8), mix(wall(fy), c, A * .3) })
        pen:p({ a - 25 * q, lo, a + 25 * q, lo, a + 25 * q + v * (tight and .15 or .5), fy,
                a - 25 * q - v * (tight and .15 or .4), fy }, c, A * .7)
        pen:p({ a - 17 * q, hi, a + 17 * q, hi, a + 62 * q, hi - 80 * q, a - 30 * q, hi - 80 * q },
              { wall(hi - 80 * q), mix(wall(hi), c, A) })
    end
    pen:r(0, fy, W, H - fy, 0, { L(0xc98f66, W * .4, H), L(0xdba67a, W * .4, fy) })
    for _, at in ipairs(g.small and {} or { .18, .42, .72 }) do pen:r(0, fy + (H - fy) * at, W, 1.4, 0, L(0xb57a55), .7) end
    local skirt = (g.small and 6 or 9) * k
    pen:r(0, fy - skirt, W, skirt, 0, L(C.CREAM, W * .3, fy))
    pen:r(0, fy - 1.5 * k, W, 2.5 * k, 0, L(C.WOOD3), .55)
end

-- The sun, the moon or lightning through the window, on the floor.
local function beam(pen, o, g)
    local P, c, a = g.P, nil, 0
    if WEATHER.kinds[o.sky].wall then return
    elseif not g.night then c, a = 0xffeeb0, g.h > 16 and .6 or .78
    elseif g.lamp == 0 and (g.h > 22 or g.h < 5) then c, a = 0x8fa0ee, .26
    else return end
    local d = (g.sun - .5) * -2 * 130 * g.k
    local from, to = P.win[1] + P.win[3] * .06, P.win[1] + P.win[3] * .94
    local m = (from + to) / 2
    for _, b in ipairs({ { from, m - 5 * g.k }, { m + 5 * g.k, to } }) do
        if g.shine then c, a = g.shine, a > .35 and 1 or 0 end
        pen:p({ b[1] + d * .5, P.floor, b[2] + d * .5, P.floor, b[2] + d * 1.25, P.h, b[1] + d * 1.25, P.h }, c, a)
    end
end

-- The window's frame, small panes above, and its sill.
local function frame(pen, o, g)
    local k, x, y, w, h = g.k, table.unpack(g.P.win)
    if g.D then return DRESS.piece(pen, g, "window", x, y, w, h, k) end
    local c, f, bar = g.L(0xfff6ea, x + w / 2, y + h), 9 * k, y + h * .27
    pen:r(x - f, y - f, w + 2 * f, f, 2 * k, c)
    pen:r(x - f, y, f, h, 0, c)
    pen:r(x + w - 1, y, f + 1, h, 0, c)     -- (over the last of the panes: it may end a pixel short)
    pen:r(x, bar - 3 * k, w, 6 * k, 0, c)
    pen:r(x + w / 2 - 3.5 * k, bar, 7 * k, y + h - bar, 0, c)
    for _, q in ipairs(g.small and {} or { .25, .5, .75 }) do pen:r(x + w * q - 2 * k, y, 4 * k, bar - y, 0, c) end
    pen:r(x - f - 7 * k, y + h - 2, w + 2 * f + 14 * k, 10 * k, 2 * k, c)
    pen:r(x - f - 3 * k, y + h + 8 * k - 2, w + 2 * f + 6 * k, 4 * k, 0, g.L(0xd9c3bf, x + w / 2, y + h))
end

local BLOWN = { 36, 18 }                -- the curtains in the wind, which sways them
local function curtains(pen, o, g)
    if g.D and g.D.pieces.curtains then return DRESS.curtains(pen, o, g) end
    local k, x, y, w, h = g.k, table.unpack(g.P.win)
    local c, f = g.L(0xd9786a, x, y + 40 * k), 9 * k
    local rod, foot = y - f - 8 * k, y + h + 14 * k
    local ink = g.ink
    pen:r(x - 32 * k, rod, w + 64 * k, 4 * k, 2 * k, ink or g.L(C.WOOD3))
    for i, s in ipairs({ -1, 1 }) do
        local edge = s < 0 and x - f or x + w + f
        local v = o.sky == "wind" and BLOWN[i] * (s < 0 and g.P.blow or 1) or 0
        local up = v > 0 and 13 + v * .3 or 0
        local function X(u) return edge + s * u * k end
        local cloth = { X(-10), rod + 2 * k, X(20), rod + 2 * k, X(19 - s * v * .3), y + h * .6, X(18 - s * v), foot - up * k,
                X(3 - s * v), foot - up * .6 * k, X(-1 - s * v * .3), y + h * .62 }
        WEATHER.blows(pen, o, i * .2, 4 * k, function()
            if ink then DRESS.sheet(pen, g, cloth) else pen:p(cloth, c) end
            if s > 0 and not g.small then
                pen:p({ X(12), rod + 2 * k, X(16), rod + 2 * k, X(15 - v), foot - up * k, X(12.5 - v), foot - up * k },
                      ink or g.L(0xc26459, x, y + 40 * k))
            end
        end)
    end
end

-- A string of lights over the window.
local function lights(pen, o, g)
    if g.small then return end
    local k, x, y, w = g.k, table.unpack(g.P.win)
    local at = {}
    for i = 0, 6 do
        at[i + 1] = { x - 26 * k + (w + 52 * k) * i / 6, y - 11 * k + sin(i / 3 % 1 * math.pi) * 15 * k }
    end
    pen:way(at, 1.3, 1.3, g.L(C.WOOD3), 1, 1)
    for _, p in ipairs(at) do
        pen:c(p[1], p[2] + 3 * k, (g.lit and 4 or 3) * k, g.lit and 0xfff0bd or g.L(0xf3d9a4, p[1], p[2]))
    end
end

-- Books, cartridges in a row with their labels, and a plant that hangs over the edge.
local function shelf(pen, o, g)
    if not g.P.shelf then return end
    local k, small, a, b, t = g.k, g.small, table.unpack(g.P.shelf)
    local function L(c, x) return g.L(c, x, t - 20 * k) end
    pen:r(a, t, b - a, 7 * k, 2 * k, L(C.WOOD, a))
    local x = a + 3 * k
    for _, book in ipairs(small and { { 9, 32, C.VIOLET }, { 8, 27, C.CORAL } }
                          or { { 11, 44, C.VIOLET }, { 9, 38, C.CORAL }, { 13, 47, C.INK }, { 8, 35, C.MUST }, { 10, 42, C.SAGE } }) do
        pen:r(x, t - book[2] * k, book[1] * k, book[2] * k, 1.5 * k, L(book[3], x))
        x = x + (book[1] + 1) * k
    end
    x = x + 5 * k
    for _, c in ipairs(small and { C.MUST, C.CORAL } or { C.MUST, C.CORAL, 0x6fb4d8 }) do
        pen:r(x, t - 22 * k, 13 * k, 22 * k, 2 * k, L(mix(c, C.INK, .15), x))
        pen:r(x + 2.5 * k, t - 18 * k, 8 * k, 9 * k, 1, L(C.CREAM, x))
        x = x + 14.5 * k
    end
    local px = b - (small and 12 or 17) * k
    pen:p({ px - 12 * k, t - 20 * k, px + 12 * k, t - 20 * k, px + 9 * k, t, px - 9 * k, t }, L(C.CREAM, px))
    for _, f in ipairs(small and { { -2.3, 26, C.SAGE2 }, { -1.1, 24, C.SAGE } }
                       or { { -2.3, 26, C.SAGE2 }, { -.7, 20, C.SAGE2 }, { -1.85, 34, C.SAGE }, { -1.2, 30, C.SAGE } }) do
        pen:leaf(px, t - 18 * k, f[1], f[2] * k, 12 * k, L(f[3], px), f[1] < -1.6 and -.7 or .7)
    end
    if small then return end
    local vine = { { px - 9 * k, t - 16 * k }, { px - 17 * k, t - 2 * k }, { px - 15 * k, t + 18 * k }, { px - 19 * k, t + 36 * k } }
    pen:way(vine, 2 * k, 1.4 * k, L(C.SAGE2, px), 1, 3)
end

-- His drawings on the wall: a ship at sea, and himself.
local function pictures(pen, o, g)
    for i, at in ipairs(g.P.pics) do
        local a, b, p, q = table.unpack(at)
        local ship, e, m = i == 1, (i == 1 and 5 or 4) * g.k, b + q * .62
        local function L(c) return g.L(c, a, b) end
        pen:r(a, b, p, q, 2, L(ship and C.WOOD or C.CREAM))
        pen:r(a + e, b + e, p - 2 * e, q - 2 * e, 1, L(ship and C.CREAM or 0xcfe0f4))
        if ship then
            pen:pie(a + p * .5, m + q * .08, p * .27, 180, 360, L(C.VIOLET))
            pen:p({ a + p * .4, m - q * .16, a + p * .52, m - q * .42, a + p * .64, m - q * .16 }, L(C.CORAL))
            pen:r(a + p * .2, m + q * .1, p * .6, 2 * g.k, 1, L(0x6fb4d8))
            pen:c(a + p * .7, b + q * .25, 4 * g.k, L(C.MUST))
        else
            pen:r(a + p * .22, b + q * .3, p * .3, q * .42, 2, L(0x83769c))
            pen:r(a + p * .22, b + q * .48, p * .46, q * .24, 2, L(0x83769c))
        end
    end
end

-- The bed under the window: his seat by day.
local function bed(pen, o, g)
    if not g.P.bed then return end
    local k, small, a, b, t, d = g.k, g.small, table.unpack(g.P.bed)
    local w, m = b - a, (a + b) / 2
    local function L(c, x) return g.L(c, x or m, t) end
    pen:e(m, d + 1, w * .53, 6 * k, g.L(0x7a4a3a), .3)
    pen:r(a, t + 20 * k, w, d - t - 20 * k, 3 * k, L(C.WOOD))
    pen:r(a, t + 20 * k, w, 5 * k, 0, L(C.WOOD2), .7)
    for _, s in ipairs(small and {} or { .04, .52 }) do
        pen:r(a + w * s, t + 36 * k, w * .44, d - t - 46 * k, 3 * k, L(0xdca578))
        pen:r(a + w * (s + .19), t + (d - t) * .56, w * .06, 4 * k, 2 * k, L(C.WOOD3))
    end
    pen:r(a - 4 * k, t - 6 * k, w + 8 * k, 28 * k, 9 * k, L(0xd6cdf4))
    pen:r(a - 4 * k, t + 9 * k, w + 8 * k, 13 * k, 6 * k, L(0xb9acdf))
    local more = o.act == "sleep" and 24 or 0           -- his pillow, plumped up for the night
    pen:r(a + (6 - more * .4) * k, t - (44 + more) * k, (50 + more) * k, (42 + more) * k, 12 * k, L(0xfffaf2, a))
    if not small then
        pen:r(a + (11 - more * .4) * k, t - (39 + more) * k, (40 + more) * k, (32 + more) * k, 9 * k, L(0xe6dff8, a))
        pen:r(a + 32 * k, t - 34 * k, 38 * k, 34 * k, 9 * k, L(C.MUST, a))
    end
    if o.act == "sleep" then return end         -- else his blanket lies folded at its foot
    pen:r(b - 74 * k, t - 13 * k, 70 * k, 15 * k, 5 * k, L(C.VIOLET, b))
    pen:r(b - 74 * k, t - 20 * k, 66 * k, 11 * k, 5 * k, L(0x8478ea, b))
    if not small then pen:r(b - 72 * k, t - 2 * k, 14 * k, 26 * k, 3 * k, L(C.VIOLET2, b)) end
end

-- His desk: the console on it and his pencils.
local function desk(pen, o, g)
    if not g.P.desk then return end
    local k, small, a, b, t, d = g.k, g.small, table.unpack(g.P.desk)
    local w, asleep = b - a, o.act == "sleep"
    local function L(c, x) return g.L(c, x or (a + b) / 2, t) end
    pen:e((a + b) / 2, d, w * .55, 5 * k, g.L(0x7a4a3a), .3)
    for _, x in ipairs({ a + 10 * k, b - 17 * k }) do
        pen:p({ x, t + 8 * k, x + 8 * k, t + 8 * k, x + 6 * k, d, x + 2 * k, d }, L(C.WOOD3))
    end
    pen:r(a + w * .45, t + 8 * k, w * .42, 18 * k, 2 * k, L(C.WOOD2))
    pen:p({ a + 9 * k, t - 28 * k, b - 9 * k, t - 28 * k, b, t + 2 * k, a, t + 2 * k }, L(0xe2ad80))
    pen:r(a, t + 2 * k, w, 7 * k, 2 * k, L(C.WOOD))
    local x, y, q = b - (small and 48 or 66) * k, t - 12 * k, small and .8 * k or k
    pen:p({ x - 2 * q, y, x + 50 * q, y, x + 47 * q, y - 40 * q, x + q, y - 40 * q }, L(mix(C.CREAM, C.VIOLET, .12), x))
    pen:r(x + 5 * q, y - 36 * q, 38 * q, 24 * q, 2 * q, asleep and 0x2d2b68 or (g.night or g.h > 17) and 0x8d86f0 or 0x4c3fd6)
    pen:r(x + 9 * q, y - 21 * q, 30 * q, 5 * q, 0, asleep and 0x3a4f80 or 0x7fd0b0)
    pen:r(x + 15 * q, y - 29 * q, 8 * q, 8 * q, 2 * q, asleep and 0x6f6bb0 or 0xfff1e8)
    if small then return end
    pen:c(x + 32 * q, y - 29 * q, 3 * q, asleep and 0x8c86c8 or 0xffd27a)
    pen:r(x + 7 * q, y - 8 * q, 9 * q, 3 * q, 1, L(C.INK, x))
    pen:c(x + 33 * q, y - 6.5 * q, 2.6 * q, L(C.CORAL, x))
    pen:c(x + 41 * q, y - 6.5 * q, 2.6 * q, L(C.MUST, x))
    x = x - 20 * k
    for _, p in ipairs({ { -3, C.CORAL, 30 }, { 1, C.MUST, 34 }, { 5, C.SAGE, 28 } }) do
        local e, l = p[1] * k, y - p[3] * k
        pen:p({ x + e - 1.5 * k, y - 12 * k, x + e + 1.5 * k, y - 12 * k, x + e * 1.9 + 1.5 * k, l, x + e * 1.9, l - 4 * k, x + e * 1.9 - 1.5 * k, l }, L(p[2], x))
    end
    pen:r(x - 7 * k, y - 19 * k, 15 * k, 19 * k, 2 * k, L(C.VIOLET, x))
end

local function rug(pen, o, g)
    if not g.P.rug then return end
    local a, b, p, q = table.unpack(g.P.rug)
    pen:e(a, b, p, q, g.L(0xa94f5c, a, b))
    pen:e(a, b, p * .9, q * .86, g.L(0xf3d9bd, a, b))
    pen:e(a, b, p * .82, q * .74, g.L(0xc9626a, a, b))
    if not g.small then pen:e(a, b, p * .43, q * .33, g.L(0xa94f5c, a, b)) end
end

local function lamp(pen, o, g)
    local k, a, d, t = g.k, table.unpack(g.P.lamp)
    local q, top = g.small and .62 * k or k, d - t
    local ink = g.L(C.INK, a, d - t / 2)
    pen:e(a, d, 21 * k, 5 * k, ink)
    pen:r(a - 1.8 * k, top + 20 * k, 3.6 * k, t - 20 * k, 1, ink)
    pen:p({ a - 17 * q, top, a + 17 * q, top, a + 33 * q, top + 42 * q, a - 33 * q, top + 42 * q },
          g.lamp > 0 and { 0xfff0c4, 0xffcb74 } or g.L(0xf0c9a2, a, top))
    pen:r(a - 33 * q, top + 40 * q, 66 * q, 3 * k, 1, g.lamp > 0 and 0xffe3a3 or g.L(C.CORAL, a, top))
end

local function armchair(pen, o, g)
    if not g.P.chair then return end
    local a, d, q = table.unpack(g.P.chair)
    local function R(x, y, w, h, r, c, at) pen:r(a + x * q, d - y * q, w * q, h * q, r * q, g.L(c, a + (at or 70) * q, d - 70 * q)) end
    pen:e(a + 74 * q, d, 84 * q, 7 * q, g.L(0x7a4a3a), .35)
    R(16, 14, 9, 14, 2, C.WOOD3)
    R(122, 14, 9, 14, 2, C.WOOD3)
    R(16, 172, 116, 150, 30, 0xdd9c3c)
    R(24, 164, 100, 120, 24, C.MUST)
    R(14, 62, 120, 48, 10, 0xdd9c3c)
    R(26, 74, 96, 26, 10, 0xf7c56c)
    R(0, 92, 30, 80, 14, C.MUST, 10)
    R(118, 92, 30, 80, 14, C.MUST, 130)
end

-- The crate with his records, the player on it.
local SLEEVES = { C.CORAL, C.CREAM, C.VIOLET, C.MUST, C.SAGE, 0xc78ad0 }
local function crate(pen, o, g)
    if not g.P.crate then return end
    local small, a, d, q = g.small, table.unpack(g.P.crate)
    local function L(c) return g.L(c, a + 40 * q, d - 30 * q) end
    local function R(x, y, w, h, r, c) pen:r(a + x * q, d - y * q, w * q, h * q, r * q, L(c)) end
    pen:e(a + 42 * q, d, 50 * q, 5 * q, g.L(0x7a4a3a), .35)
    R(0, 46, 84, 46, 3, C.WOOD2)
    R(5, 41, 74, 36, 2, 0x7a4c3a)
    if not small then
        for i, c in ipairs(SLEEVES) do R(9 + (i - 1) * 11.4, 36 - (i - 1) % 3, 8, 31 + (i - 1) % 3, 0, c) end
        R(0, 24, 84, 9, 0, C.WOOD)
    end
    R(-3, 58, 90, 13, 4, C.VIOLET2)
    R(-3, 60, 90, 6, 3, C.VIOLET)
    pen:e(a + 34 * q, d - 61 * q, 31 * q, 6.5 * q, 0x17142a)
    pen:e(a + 34 * q, d - 61 * q, 11 * q, 2.4 * q, L(C.CORAL))
    if small then return end
    pen:line(a + 76 * q, d - 66 * q, a + 58 * q, d - 62 * q, 2.4 * q, L(C.CREAM))
    pen:c(a + 77 * q, d - 65 * q, 3.4 * q, L(C.CREAM))
end

-- A light on the sill while he sleeps, and the plant he waters.
local LEAVES = { { -2.6, 78, 26, C.SAGE2, -.5 }, { -.55, 74, 26, C.SAGE2, .55 }, { -2.15, 118, 32, C.SAGE, -.35 },
                 { -1.05, 108, 32, C.SAGE, .35 }, { -1.6, 132, 32, C.SAGE2, .15 }, { -2.4, 60, 22, 0x86c9a8, -.6 },
                 { -.85, 62, 22, 0x86c9a8, .6 } }
local function plant(pen, o, g)
    local k, P = g.k, g.P
    if o.act == "sleep" then
        local x, y = P.win[1] + P.win[3] * .9, P.win[2] + P.win[4] - 2
        pen:c(x, y - 9 * k, 24 * k, 0xffcf8a, .18)
        pen:r(x - 6 * k, y - 3 * k, 12 * k, 4 * k, 1, g.L(C.WOOD3))
        pen:c(x, y - 11 * k, 9 * k, 0xffdf9e)
    end
    if P.plant then
        local x, d, q = table.unpack(P.plant)
        local function L(c) return g.L(c, x, d - 60 * q) end
        pen:e(x, d, 32 * q, 6 * q, g.L(0x7a4a3a), .35)
        for i = g.small and 3 or 1, #LEAVES do
            local f = LEAVES[i]
            pen:leaf(x, d - 34 * q, f[1], f[2] * q, f[3] * q, L(f[4]), f[5])
        end
        pen:p({ x - 25 * q, d - 42 * q, x + 25 * q, d - 42 * q, x + 19 * q, d, x - 19 * q, d }, L(0xf6efe6))
        pen:r(x - 28 * q, d - 46 * q, 56 * q, 10 * q, 3 * q, L(0xffffff))
        pen:r(x - 22.5 * q, d - 24 * q, 45 * q, 6 * q, 0, L(C.VIOLET))
    end
    pen:r(0, P.h - 5 * k, P.w, 5 * k, 0, g.L(C.WOOD3, P.w / 2, P.h))    -- the floor's own edge
end

-- The picture's texts in their order. What the glass's step can change is written again: with it
-- (1), or on a beat of his (2), so that a beat has one place.
local function still(...)
    local parts = { ... }
    return function(pen, o, g) for _, part in ipairs(parts) do part(pen, o, g) end end
end
-- What stands in a theme's own dressing (dress.lua), each in the box of its place.
local function dressed(pen, o, g)
    local P, k = g.P, g.k
    local function put(name, ...) DRESS.piece(pen, g, name, ...) end
    local function span(name, at) if at then put(name, at[1], at[3], at[2] - at[1], (at[4] or at[3]) - at[3], k) end end
    span("shelf", P.shelf)
    for i, at in ipairs(P.pics) do put("picture" .. i, at[1], at[2], at[3], at[4], k) end
    span("bed", P.bed)
    span("desk", P.desk)
    local a, b, w, h = table.unpack(P.rug)
    put("rug", a - w, b - h, 2 * w, 2 * h, k)
    put("lamp", P.lamp[1], P.lamp[2] - P.lamp[3], 0, P.lamp[3], k)
    for _, name in ipairs({ "chair", "crate", "plant" }) do
        if name == "plant" then put("night", P.win[1], P.win[2], P.win[3], P.win[4], k) end
        if P[name] then put(name, P[name][1], P[name][2], 0, 0, P[name][3]) end
    end
    put("edge", 0, P.floor, P.w, P.h - P.floor, k)
end
local undressed = still(lights, shelf, pictures, bed, desk, rug, lamp, armchair, crate, plant)

local TEXTS = { { WEATHER.draw, 1 }, { walls }, { beam }, { frame }, { curtains, 1 },
                { function(pen, o, g) (g.D and dressed or undressed)(pen, o, g) end } }

local BEAT = 250                       -- how long he is on his way to a pose: until the next is due
function PICTURES.room(look)
    local plain = PICTURES.plain(look)
    local ground = tonumber(look.colors.panel:sub(2), 16)
    local D = DRESS.read(look.dress)
    local self, beat = { lamp = true, up = true }, 0    -- Home's lamps show by day too, its words stand high; his steps go on, whatever is drawn anew
    -- `clear`: `words`, where Home's words stand (plan_for); `lit`, whether the light is on in each
    -- of Home's rooms that has one: his lamp stays dark where all of them are; `clock`, the real
    -- hour, which says what he does; `sun`, the hour by the sun, which says how light it is.
    function self:at(w, h, hour, sky, dark, clear, whole)
        clear = clear or {}
        local P = plan_for(w, h, clear.words or {})
        if not P then return plain:at(w, h, hour, sky, dark, clear, whole) end
        local clock = clear.clock or hour
        local sun = clear.sun or clock
        local o = { sky = WEATHER.of(sky), D = D, dark = dark }
        o.act = MOY.doing(clock, o.sky)
        -- the hour's light, or where the theme shows the other one, an evening's by the lamp or a late sun's
        -- (a dressing says itself what the words stand on, so its window has the real one)
        if D then o.hour = sun
        elseif dark then o.hour = (sun < DAWN or sun >= DUSK) and sun or 21
        else o.hour = clamp(sun, DAWN, DUSK - .1) end
        local known, on = false, false
        for _, v in pairs(clear.lit or {}) do known, on = true, on or v end
        o.lamp = on or not known
        local pen, texts, g = PEN.new(P.w, P.h * (whole or h) / h), {}, nil
        local function room(turn)
            g = light_of(P, o)
            for i, text in ipairs(TEXTS) do
                if not turn or text[2] == turn then
                    text[1](pen, o, g)
                    texts[i] = pen:take()
                end
            end
        end
        local pose                      -- his shapes as he stands, or where he is on his way to
        local function him(ms)
            pen.eases = ms and not PEN.still
            MOY.draw(pen, o, g)
            local now = pen:list()
            texts[#TEXTS + 1] = pen.eases and PEN.ease(pose, now, ms) or table.concat(now)
            pose = now
        end
        local was
        local function bytes()
            local now = table.concat(texts)
            if now == was then return nil end
            was = now
            return PEN.drawing(ground, now)
        end
        o.slow, o.step = WEATHER.clocks(o.sky, beat)
        room()
        him()
        return bytes(), function()
            beat = beat + 1
            local slow, step = WEATHER.clocks(o.sky, beat)
            if slow ~= o.slow then
                o.slow = slow
                room(1)
            end
            o.step = step
            him(BEAT)
            return bytes()
        end
    end
    -- What it takes at the right: it looks for its own place, and has room for a plain wall always.
    function self:keeps() return 0 end
    return self
end
