-- The weather in the window of Moy's room (room.lua): what each kind makes of the light, what is
-- behind the glass, and how it moves.
--
--   WEATHER.of(word) -> Home Assistant's word for the weather as one of this file's kinds
--   WEATHER.kinds    a kind's colours: `sky` the upper and the lower by day, then by night, and how
--                    strongly; `wall`, `tint` (the light on all things) and `far` by day, by night
--                    and how strongly; `dim`: the lamp is on by day
--   WEATHER.clocks(kind, beat) -> the window's step and Moy's; four beats a second
--   WEATHER.flash(o), WEATHER.veil(o) -> lightning's light and a cloud over the sun, 0 to 1
--   WEATHER.draw(pen, o, g)  what the glass shows, all of it within g.P.win; the wall comes over
--                    its edges. `o` is what the room is drawn from, `g` its light.

local sin, cos, min, max = math.sin, math.cos, math.min, math.max
local mix, clamp, slot, dice = PEN.mix, PEN.clamp, PEN.slot, PEN.dice

local OF = {
    sunny = "clear", ["clear-night"] = "clear", partlycloudy = "partly", cloudy = "cloud", fog = "fog",
    windy = "wind", ["windy-variant"] = "wind", rainy = "rain", pouring = "pour", hail = "pour",
    lightning = "storm", ["lightning-rainy"] = "storm", snowy = "snow", ["snowy-rainy"] = "snow",
    exceptional = "cloud",
}
local KINDS = {
    clear = {}, partly = {},
    wind = { sky = { 0x86a9d4, 0xd9e2e4, 0x1b2450, 0x3f4a82, .45 } },
    cloud = { sky = { 0x8c96ad, 0xc3c9d5, 0x2a2f4e, 0x4d5274, .94 }, wall = { 0xd9dce5, 0x20243f, .8 },
              tint = { 0xd2d7e2, 0x565c86, .65 }, far = { 0x7f88a4, 0x23284a, .7 } },
    fog = { sky = { 0xcfd4db, 0xebebe8, 0x454b68, 0x666c86, .96 }, wall = { 0xe8e9ea, 0x2a2e4a, .8 },
            tint = { 0xe6e9ee, 0x5f6588, .6 }, far = { 0xc3c9d2, 0x565c78, .9 } },
    rain = { sky = { 0x56627f, 0x8794ad, 0x10162c, 0x2b3553, .95 }, wall = { 0xbac3d4, 0x151d37, .88 },
             tint = { 0xa6b1c8, 0x424d76, .75 }, far = { 0x6a7690, 0x1b2340, .85 }, dim = true },
    pour = { sky = { 0x434e6a, 0x6d7a95, 0x0b1023, 0x222b47, .97 }, wall = { 0xaeb8cb, 0x111831, .92 },
             tint = { 0x929eb8, 0x38426a, .82 }, far = { 0x58647f, 0x161d38, .92 }, dim = true },
    storm = { sky = { 0x393b5c, 0x6b6d90, 0x0c0d22, 0x25264a, .97 }, wall = { 0xaeb1cb, 0x14152f, .92 },
              tint = { 0x9093b5, 0x3a3c69, .84 }, far = { 0x50527a, 0x16173a, .92 }, dim = true },
    snow = { sky = { 0x7f95c0, 0xb7c6e0, 0x222c58, 0x4a5890, .94 }, wall = { 0xe0e9f9, 0x232c57, .85 },
             tint = { 0xdfe9fb, 0x7382ba, .8 }, far = { 0x8094bd, 0x2c3766, .7 } },
}
local WET = { rain = true, pour = true, storm = true }
local QUICK = { rain = true, pour = true, storm = true, snow = true, wind = true }
local WHITE, LIGHTNING = 0xffffff, 0xfdf6d0

WEATHER = { kinds = KINDS, wet = WET, quick = QUICK }
function WEATHER.of(word) return OF[word or ""] or "clear" end

-- In quick weather the window and Moy take turns, else the window has one beat in eight.
function WEATHER.clocks(kind, beat)
    if QUICK[kind] then return (beat + 1) // 2, beat // 2 end
    return beat // 8, beat - beat // 8
end

-- Lightning: one slow swell of light every 22 seconds, half as bright while he sleeps.
local SWELL = { [4] = .3, [5] = .8, [6] = .45, [7] = .18 }
function WEATHER.flash(o)
    if o.sky ~= "storm" then return 0 end
    return (SWELL[o.slow % 44] or 0) * (o.act == "sleep" and .5 or 1)
end
function WEATHER.veil(o)
    if o.sky ~= "partly" then return 0 end
    return 1 - clamp((math.abs(o.slow * 5 % 200 - 100) - 18) / 34, 0, 1)
end

-- Points given from (ox, oy) in units of `k`, as pen:p takes them.
local function from(ox, oy, k, points)
    local out = {}
    for i = 1, #points, 2 do out[i], out[i + 1] = ox + points[i] * k, oy + points[i + 1] * k end
    return out
end

local function clouds(pen, o, g, sx, sy)
    local x, y, w, h = table.unpack(g.P.win)
    local k, n, sky, night, small = g.k, o.slow, o.sky, g.night, g.small
    local cc = night and mix(g.top, 0x8d86c4, sky == "partly" and .62 or .42) or mix(WHITE, g.low, .22)
    if sky == "clear" then
        pen:cloud(x + (w * .2 + n * 3) % (w + 100 * k) - 50 * k, y + h * .5, .42 * k, cc, mix(cc, g.low, .5))
    elseif sky == "partly" then
        pen:cloud(sx + (n * 5 % 200 - 100) * 1.5 * k, sy + 20 * k, .95 * k, cc, mix(cc, g.low, .45))
        pen:cloud(x + (w * .75 + n * 3) % (w + 140 * k) - 60 * k, y + h * .24, .6 * k, cc, mix(cc, g.low, .5))
        if not small then
            pen:cloud(x + (w * .3 + n * 2) % (w + 140 * k) - 60 * k, y + h * .58, .5 * k, cc, mix(cc, g.low, .5))
        end
    elseif sky == "wind" then
        for _, c in ipairs({ { .1, .18, 150 }, { .6, .33, 110 }, { .35, .48, 130 } }) do
            local l = c[3]
            local cx = x + (w * c[1] + n * 13 * k) % (w + l * k) - l * k * .5
            pen:e(cx, y + h * c[2], l * .5 * k, 9 * k, cc, .9)
            pen:e(cx + l * .16 * k, y + h * c[2] - 6 * k, l * .24 * k, 9 * k, cc, .9)
        end
    elseif sky ~= "fog" then                        -- a closed sky, its banks in two depths
        local heavy = WET[sky]
        local a = mix(g.top, night and 0x7e82aa or WHITE, heavy and .14 or .52)
        local b = mix(g.top, night and 0x080b1c or 0x2c3350, heavy and .42 or .24)
        local v = QUICK[sky] and n // 4 or n         -- one step in four: they reach past the window
        pen:r(x, y, w, h * (heavy and .2 or .16), 0, mix(a, b, .6))
        local SIZES = { .2, .15, .23, .17, .18, .14, .21, .16 }
        for i = 0, small and 4 or 7 do
            local back, q = i % 2 == 1, h * SIZES[i + 1]
            local go = w + 3.4 * q
            local cx = x - 1.7 * q + (i * .381 * go + v * (back and 2 or 4) * k) % go
            pen:e(cx, y + h * (back and .13 or heavy and .25 or .33) * (heavy and 1.12 or 1), q * 1.7, q * .8,
                  { mix(a, b, back and .5 or 0), mix(a, b, back and 1 or .8) })
        end
    end
end

-- The sea and the island with its light.
local ISLAND = { -70, 1, -52, -10, -28, -15, -8, -42, 9, -50, 24, -32, 46, -20, 74, 1 }
local function sea(pen, o, g, hz)
    local x, _, w, h = table.unpack(g.P.win)
    pen:r(x, hz, w, h * .3, 0, { mix(g.far, g.low, .62), mix(g.far, g.low, .3) })
    local ix, q = x + w * .52, g.k * .62
    pen:p(from(ix, hz, q, ISLAND), g.far)
    if g.small then return end
    pen:p(from(ix, hz, q, { -41, -10, -38, -40, -31, -40, -28, -10 }), mix(g.far, WHITE, .55))
    pen:r(ix - 39 * q, hz - 47 * q, 9 * q, 7 * q, 1,
          g.night and slot(o.slow, 5) % 2 == 1 and 0xfff0b0 or mix(g.far, 0xffd27a, .5))
end

-- The roofs of the town: in fog they fade, in rain their lights run down the glass.
local ROOFS = { { -.02, .22, 46 }, { .17, .19, 32 }, { .33, .24, 52 }, { .55, .19, 30 } }
local function town(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local k, hr, night, sky = g.k, g.h, g.night, o.sky
    local wet, fog, snow, base = WET[sky], sky == "fog", sky == "snow", y + h
    local one = mix(g.far, night and 0x0e1236 or wet and 0x39435f or snow and 0x5b6a9a or 0x6b4f8e, fog and .1 or .5)
    local two = mix(one, night and 0x0a0d2a or wet and 0x2c3450 or snow and 0x46548a or 0x4a3676, fog and .12 or .35)
    local white = night and 0xbcc6f0 or WHITE
    local lights = night and hr > 19 or hr > 17.3 or wet and hr > 6 and hr < 22.5
    for i = 0, g.small and 2 or 3 do
        local X, W = x + w * ROOFS[i + 1][1], w * ROOFS[i + 1][2]
        local H, pk = ROOFS[i + 1][3] * min(k, h / 175), min(W * .34, h * .1)
        local odd = i % 2 == 1
        local c = odd and two or one
        if fog then c = mix(c, g.low, odd and .3 or .62) end
        pen:p({ X, base + 2, X, base - H, X + W / 2, base - H - pk, X + W, base - H, X + W, base + 2 }, c)
        if snow then
            pen:p({ X - 3 * k, base - H + 5 * k, X - 3 * k, base - H - k, X + W / 2, base - H - pk - 6 * k,
                    X + W + 3 * k, base - H - k, X + W + 3 * k, base - H + 5 * k, X + W / 2, base - H - pk + 9 * k }, white)
        end
        for j, e in ipairs(g.small and {} or odd and { .42 } or { .24, .6 }) do
            local on
            if lights then on = (i + j - 1) % 3 ~= 0 or wet else on = hr < 7 and hr > 5.4 and i == 2 end
            local wx, wy = X + W * e, base - H + 9 * k
            if fog and on then pen:c(wx + 4 * k, wy + 5 * k, 11 * k, 0xffe2ac, .3) end
            pen:r(wx, wy, 8 * k, 10 * k, 1, on and (fog and 0xffe7bd or 0xffd98c) or mix(c, g.low, .22))
            if wet and on then
                pen:p({ wx - k, wy + 6 * k, wx + 9 * k, wy + 6 * k, wx + 12 * k, wy + 17 * k, wx + 8 * k, wy + 29 * k,
                        wx + 11 * k, base, wx + 2 * k, base, wx - 2 * k, wy + 29 * k, wx + 2 * k, wy + 17 * k }, 0xffc873, .3)
            end
        end
    end
end

-- The tree by the house, which leans in the wind.
local LEAN = { [0] = .2, .34, .27, .4 }
local function tree(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local night, sky, base = g.night, o.sky, y + h
    local function by_night(c) return night and mix(c, 0x1a2048, .62) or c end
    local lean = sky == "wind" and LEAN[o.slow % 4] or WET[sky] and .05 or 0
    local X, H, q = x + w * .87, h * .52, h / 214
    local function at(v) return X - lean * v * v * H * .9, base - v * H end
    local leaf
    if sky == "snow" then leaf = by_night(0x6d86a0)
    elseif sky == "fog" then leaf = mix(g.far, g.low, .35)
    else leaf = mix(g.far, by_night(WET[sky] and 0x3f5f5c or g.h > 16.5 and not night and 0x8a7a5c or 0x5d9a7c), .7) end
    local deep = sky == "fog" and mix(g.far, g.low, .15) or mix(leaf, by_night(0x2a2d55), .35)
    local ax, ay = at(.62)
    local cx, cy = at(.84)
    local ex, ey = at(1.02)
    local mx, my = at(.5)
    pen:p({ X - 5 * q, base + 2, mx - 3 * q, my, ax, ay, mx + 3 * q, my, X + 5 * q, base + 2 }, deep)
    pen:e(ax - 20 * q - lean * 26 * q, ay + 6 * q, 30 * q, 21 * q, deep)
    pen:e(ax + 20 * q - lean * 14 * q, ay, 30 * q, 24 * q, leaf)
    pen:e(cx - lean * 34 * q, cy - 3 * q, 33 * q, 25 * q, leaf)
    pen:e(ex - lean * 60 * q, ey + 2 * q, 20 * q, 16 * q, mix(leaf, WHITE, night and .05 or .14))
    if sky == "snow" then
        local white = night and 0xbcc6f0 or WHITE
        pen:e(ax - 25 * q, ay - 7 * q, 22 * q, 7 * q, white)
        pen:e(ax + 27 * q, ay - 14 * q, 20 * q, 8 * q, white)
        pen:e(ex, ey - 8 * q, 18 * q, 9 * q, white)
    end
end

local LEAVES = { [0] = 0xe0913f, 0xc8653f, 0xd8b04a }
local function leaves(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local k, n = g.k, o.slow
    for i = 0, g.small and 3 or 7 do
        local R = dice(i * 71 + 5)
        local X = x + w - (R(0, w) + n * (22 + i % 3 * 9) * k) % (w + 10 * k)
        local Y = y + h * R(.3, .92) + sin(n * 1.3 + i * 2) * 9 * k
        local a, l = n * .9 + i, 8 * big
        local cx, cy = cos(a) * l, sin(a) * l
        pen:p({ X + cx, Y + cy, X - cy * .42, Y + cx * .42, X - cx, Y - cy, X + cy * .42, Y - cx * .42 },
              g.night and mix(LEAVES[i % 3], 0x1a2048, .62) or LEAVES[i % 3])
    end
end

local function fog(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local c = mix(g.low, g.night and 0x8a90a8 or WHITE, .3)
    for _, b in ipairs({ { .9, .1, 2, .45 }, { .75, .55, 3, .6 }, { 1, .3, 1, .76 }, { .7, .8, 2, .92 } }) do
        local W = w * b[1]
        local X = x + (w * b[2] + o.slow * b[3] * g.k) % (w + W) - W * .6
        pen:e(X + W / 2, y + h * b[4], W * .62, h * .13 * .95, c, .5)
    end
end

local function snow(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local k, n = g.k, o.slow
    for i = 0, g.small and 8 or 19 do
        local R, z = dice(i * 41 + 7), i % 3
        local X, v = R(0, w), (z == 0 and 9 or z == 1 and 13 or 19) * k
        pen:c(x + (X + sin(n * .45 + i) * 7 * k + w) % w, y + (R(0, h) + n * v) % (h + 8 * k) - 4 * k,
              (z == 0 and 1.7 or z == 1 and 2.8 or 4.4) * big, WHITE, g.night and .9 or .98)
    end
    local white = g.night and 0xbcc6f0 or WHITE
    for _, d in ipairs({ { .2, .27, 21 }, { .8, .3, 17 }, { .5, .24, 10 } }) do
        pen:e(x + w * d[1], y + h, w * d[2], d[3] * k, white)
    end
end

-- Rain in two depths, a shape two streaks that begin at one height; drops on the pane, which take
-- the beads in their way and grow; and lightning.
local BOLT = { 0, 30, 13, 30, 3, 74, 15, 74, -12, 132, -3, 86, -14, 86 }
local function rain(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local k, n, small, night, base = g.k, o.slow, g.small, g.night, y + h
    local hard = o.sky ~= "rain"
    local ink, num, lean = night and 0x9fb0e6 or 0xe8effc, small and 7 or hard and 14 or 12, hard and .3 or .17
    -- a shape is two streaks, one over the other: side by side its box is as wide as the window, and what
    -- a shape costs is its box
    for i = 0, num - 1 do
        local near, R = i % 2 == 1, dice(i * 97 + 23 + n * 131)
        local l = h * (near and (hard and .52 or .3) or hard and .26 or .17)
        local wide = (near and (hard and 3.6 or 2.3) or hard and 2 or 1.4) * big
        local most = w - lean * l - wide
        local X, Y = x + lean * l + clamp((i + .5) / num + R(-.03, .03), 0, 1) * most, y - l * .3 + R(0, h * .42)
        local Z, V = clamp(X + R(-.08, .08) * w, x + lean * l, x + lean * l + most), Y + h * R(.46, .54)
        local a = min(l, base + 6 - Y)
        local b = min(l * R(.6, 1), base + 6 - V)
        pen:p({ X, Y, X - lean * a, Y + a, X - lean * a + wide, Y + a, X + wide, Y,
                Z, V, Z - lean * b, V + b, Z - lean * b + wide, V + b, Z + wide, V }, ink, near and .6 or .42)
    end
    if hard then pen:r(x, y + h * .74, w, h * .26, 0, mix(g.low, night and 0x5a6690 or WHITE, .25), .42) end
    for i = 0, small and 0 or hard and 1 or 2 do
        local X, c = x + w * (i == 0 and .17 or i == 1 and .68 or .4), (n * (hard and 2 or 1) + i * 9) % 26
        local Y, bead = y + h * (.06 + c / 26 * .9), y + h * (i == 0 and .52 or i == 1 and .4 or .66)
        local ate = Y > bead
        local r = (ate and 4.4 or 3.3) * big
        pen:p({ X - r * .3, Y - 58 * k, X + r * .3, Y - 58 * k, X + r * .8, Y, X - r * .8, Y }, WHITE, .3)
        pen:e(X, Y, r, r * 1.35, WHITE, .78)
        pen:e(X + k, bead, ate and 0 or 3 * big, ate and 0 or 3.6 * big, WHITE, ate and 0 or .8)
    end
    for i = 0, small and 1 or 2 do                      -- where drops burst on the sill
        local R = dice(i * 17 + n * 61)
        local X, q, Y = x + w * (i + R(.1, .9)) / 3, (hard and 10 or 7.5) * big, base - 1
        pen:p({ X - q * 1.1, Y - q * .9, X - q * .1, Y - q * .2, X + q * .9, Y - q * 1.25, X + q * .5, Y + 2, X - q * .5, Y + 2 }, ink, .8)
    end
    if o.sky == "storm" then
        local f = g.flash
        pen:p(from(x + w * (n % 88 < 44 and .3 or .62), y, h / 214, BOLT), LIGHTNING,
              f <= .4 and 0 or (f > .5 or o.act == "sleep") and .95 or .4)
    end
end

local function open_sky(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local hr, n, sky, night = g.h, o.slow, o.sky, g.night
    local open = not KINDS[sky].wall                    -- stars, the sun and the moon are seen
    pen:r(x, y, w, h, 0, { g.top, g.low })
    if night and open and (hr < 5.8 or hr > 20) then
        for i = 0, (g.small and 4 or sky == "clear" and 13 or 6) - 1 do
            local R = dice(i * 53 + 11)
            local sx, sy = x + R(w * .04, w * .96), y + R(h * .04, h * .55)
            pen:c(sx, sy, g.small and .8 or i % 3 ~= 0 and 1.5 or 2.4, 0xece6ff, slot(n, 3) % 13 == i and .3 or .95)
        end
    end
    local moon = night and hr > 19 or hr < 5.6
    local t = moon and (hr + 4) % 24 / 9.8 or g.sun
    local sx, sy = x + w * (.1 + .8 * t), y + h * (.62 - (moon and .36 or .44) * sin(clamp(t, 0, 1) * math.pi))
    if open then
        local r = (moon and 17 or 21) * big
        if not moon then
            pen:c(sx, sy, r * 2.1, 0xfff0c0, .16)
            pen:c(sx, sy, r * 1.5, 0xfff0c0, .24)
        end
        pen:c(sx, sy, r, moon and 0xf6efff or (hr > 16.5 or hr < 7.6) and 0xffe2a2 or 0xfff3c4)
        if moon then pen:c(sx - r * .42, sy - r * .2, r * .93, mix(g.top, g.low, (sy - y) / h)) end
    end
    clouds(pen, o, g, sx, sy)
end

-- A theme's dressing (dress.lua) has its own town, and one in ink its own sky; what falls and flies
-- before them is the same, in ink a shape seen or not.
function WEATHER.draw(pen, o, g)
    local sky, big, D = o.sky, max(g.k, .55), g.D
    pen.square = D and not D.line
    if D and D.line then DRESS.sky(pen, o, g) else open_sky(pen, o, g, big) end
    if D then DRESS.town(pen, o, g)
    else
        if not WET[sky] and sky ~= "fog" then sea(pen, o, g, g.P.win[2] + g.P.win[4] * .7) end
        town(pen, o, g)
        tree(pen, o, g)
    end
    if D and D.line then
        if sky == "fog" then return DRESS.fog(pen, o, g) end
        pen.paint = function(kind, c, a) return c == LIGHTNING and g.shine or g.pen, a > .35 and kind ~= "r" and 1 or 0 end
    end
    if sky == "wind" then leaves(pen, o, g, big)
    elseif sky == "fog" then fog(pen, o, g)
    elseif sky == "snow" then snow(pen, o, g, big)
    elseif WET[sky] then rain(pen, o, g, big) end
    pen.square, pen.paint = nil, nil
end
