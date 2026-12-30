-- The weather in the window of Moy's room (room.lua): what each kind makes of the light, what is
-- behind the glass, and how it moves.
--
--   WEATHER.of(word) -> Home Assistant's word for the weather as one of this file's kinds
--   WEATHER.kinds    a kind's colours: `sky` the upper and the lower by day, then by night, and how
--                    strongly; `wall`, `tint` (the light on all things) and `far` by day, by night
--                    and how strongly; `dim`: the lamp is on by day
--   WEATHER.clocks(kind, beat) -> the window's step and Moy's; four beats a second
--   WEATHER.blows(pen, o, from, far, f)  f's shapes, which the wind sways `far` to either side
--   WEATHER.flash(o) -> lightning's light, 0 to 1
--   WEATHER.draw(pen, o, g)  what the glass shows, all of it within g.P.win; the wall comes over
--                    its edges. `o` is what the room is drawn from, `g` its light.

local sin, cos, min, max = math.sin, math.cos, math.min, math.max
local mix, clamp, slot, dice = PEN.mix, PEN.clamp, PEN.slot, PEN.dice

local OF = {
    sunny = "clear", ["clear-night"] = "clear", partlycloudy = "partly", cloudy = "cloud", fog = "fog",
    windy = "wind", ["windy-variant"] = "wind", rainy = "rain", pouring = "pour", hail = "pour",
    lightning = "storm", ["lightning-rainy"] = "storm", snowy = "snow", ["snowy-rainy"] = "sleet",
    exceptional = "cloud",
}
local KINDS = {
    clear = {}, partly = {},
    wind = { sky = { 0x86a9d4, 0xd9e2e4, 0x1b2450, 0x3f4a82, .45 } },
    cloud = { sky = { 0x8c96ad, 0xc3c9d5, 0x2a2f4e, 0x4d5274, .94 }, wall = { 0xd9dce5, 0x20243f, .8 },
              tint = { 0xd2d7e2, 0x565c86, .65 }, far = { 0x7f88a4, 0x23284a, .7 } },
    fog = { sky = { 0xcfd4db, 0xebebe8, 0x454b68, 0x666c86, .96 }, wall = { 0xe8e9ea, 0x2a2e4a, .8 },
            tint = { 0xe6e9ee, 0x5f6588, .6 }, far = { 0xc3c9d2, 0x565c78, .9 } },
    rain = { sky = { 0x93a1b6, 0xc6ced6, 0x1b2342, 0x3a4668, .9 }, wall = { 0xd3dae4, 0x1b2341, .75 },
             tint = { 0xccd3e0, 0x4f598a, .6 }, far = { 0x8b98ad, 0x232b50, .75 } },
    sleet = { sky = { 0x76839b, 0xa9b4c3, 0x1c2546, 0x3d4a70, .94 }, wall = { 0xcbd3e0, 0x1b2341, .82 },
              tint = { 0xbfc9da, 0x4f5a8c, .7 }, far = { 0x76849d, 0x242d55, .8 } },
    pour = { sky = { 0x1f273c, 0x46526b, 0x060914, 0x151b32, .98 }, wall = { 0xaeb7c8, 0x0d142b, .95 },
             tint = { 0x7782a2, 0x2c355c, .9 }, far = { 0x323c54, 0x0e142b, .95 }, dim = true },
    storm = { sky = { 0x262341, 0x565074, 0x09081a, 0x1f1d3c, .98 }, wall = { 0xb3b3cb, 0x100f28, .97 },
              tint = { 0x7a789f, 0x312f5c, .9 }, far = { 0x38355a, 0x100f2b, .95 }, dim = true },
    snow = { sky = { 0x7f95c0, 0xb7c6e0, 0x222c58, 0x4a5890, .94 }, wall = { 0xe0e9f9, 0x232c57, .85 },
             tint = { 0xdfe9fb, 0x7382ba, .8 }, far = { 0x8094bd, 0x2c3766, .7 } },
}
local HEAVY = { pour = true, storm = true }
local WHITE, LIGHTNING = 0xffffff, 0xfdf6d0

WEATHER = { kinds = KINDS, heavy = HEAVY }
function WEATHER.of(word) return OF[word or ""] or "clear" end

-- Moy has every beat; the window every other in a storm, else one in eight. (What drifts and
-- falls there moves by itself.)
function WEATHER.clocks(kind, beat)
    return kind == "storm" and (beat + 1) // 2 or beat // 8, beat
end

-- Lightning: one slow swell of light every 22 seconds, half as bright while he sleeps.
local SWELL = { [4] = .3, [5] = .8, [6] = .45, [7] = .18 }
function WEATHER.flash(o)
    if o.sky ~= "storm" then return 0 end
    return (SWELL[o.slow % 44] or 0) * (o.act == "sleep" and .5 or 1)
end

function WEATHER.blows(pen, o, from, far, f)
    if o.sky ~= "wind" then return f() end
    pen:moving({ sway = far, every = 2.6, from = from }, f)
end

-- Points given from (ox, oy) in units of `k`, as pen:p takes them.
local function from(ox, oy, k, points)
    local out = {}
    for i = 1, #points, 2 do out[i], out[i + 1] = ox + points[i] * k, oy + points[i + 1] * k end
    return out
end

local function clouds(pen, o, g, sx, sy)
    local x, y, w, h = table.unpack(g.P.win)
    local k, sky, night, small = g.k, o.sky, g.night, g.small
    local cc = night and mix(g.top, 0x8d86c4, sky == "partly" and .62 or .42) or mix(WHITE, g.low, .22)
    -- a cloud that crosses the sky in turn, `v` a second, `at` of the way on
    local function cross(cy, size, wide, off, at, v, foot)
        pen:moving({ x = w * at, vx = v * k, sx = w + wide * k }, function()
            pen:cloud(x - off * k, cy, size * k, cc, mix(cc, g.low, foot))
        end)
    end
    if sky == "clear" then
        cross(y + h * .5, .42, 100, 50, .2, 1.5, .5)
    elseif sky == "partly" then
        pen:moving({ vx = 3.75 * k, sx = 300 * k }, function()      -- over the sun
            pen:cloud(sx - 150 * k, sy + 20 * k, .95 * k, cc, mix(cc, g.low, .45))
        end)
        cross(y + h * .24, .6, 140, 60, .75, 1.5, .5)
        if not small then cross(y + h * .58, .5, 140, 60, .3, 1, .5) end
    elseif sky == "wind" then
        for _, c in ipairs({ { .1, .18, 150 }, { .6, .33, 110 }, { .35, .48, 130 } }) do
            local l = c[3]
            pen:moving({ x = w * c[1], vx = 26 * k, sx = w + l * k }, function()
                local cx = x - l * k * .5
                pen:e(cx, y + h * c[2], l * .5 * k, 9 * k, cc, .9)
                pen:e(cx + l * .16 * k, y + h * c[2] - 6 * k, l * .24 * k, 9 * k, cc, .9)
            end)
        end
    elseif sky ~= "fog" then                        -- a closed sky, its banks in two depths
        local heavy = HEAVY[sky]
        local a = mix(g.top, night and 0x7e82aa or WHITE, heavy and .14 or .52)
        local b = mix(g.top, night and 0x080b1c or 0x2c3350, heavy and .42 or .24)
        pen:r(x, y, w, h * (heavy and .2 or .16), 0, mix(a, b, .6))
        local SIZES = { .2, .15, .23, .17, .18, .14, .21, .16 }
        for i = 0, small and 4 or 7 do
            local back, q = i % 2 == 1, h * SIZES[i + 1]
            local go = w + 3.4 * q
            local at = i * .381 * go % go
            local function bank(cx)
                pen:e(cx, y + h * (back and .13 or heavy and .25 or .33) * (heavy and 1.12 or 1), q * 1.7, q * .8,
                      { mix(a, b, back and .5 or 0), mix(a, b, back and 1 or .8) })
            end
            if heavy then bank(x - 1.7 * q + at)            -- (they reach past the window)
            else pen:moving({ x = at, vx = (back and 1 or 2) * k, sx = go }, function() bank(x - 1.7 * q) end) end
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
    local wet, fog, snow, base = HEAVY[sky], sky == "fog", sky == "snow", y + h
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
local function tree(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local night, sky, base = g.night, o.sky, y + h
    local function by_night(c) return night and mix(c, 0x1a2048, .62) or c end
    local lean = (sky == "wind" or HEAVY[sky]) and .34 or 0
    local X, H, q = x + w * .87, h * .52, h / 214
    local function at(v) return X - lean * v * v * H * .9, base - v * H end
    local leaf
    if sky == "snow" then leaf = by_night(0x6d86a0)
    elseif sky == "fog" then leaf = mix(g.far, g.low, .35)
    else leaf = mix(g.far, by_night(HEAVY[sky] and 0x2f4d4c or g.h > 16.5 and not night and 0x8a7a5c or 0x5d9a7c), .7) end
    local deep = sky == "fog" and mix(g.far, g.low, .15) or mix(leaf, by_night(0x2a2d55), .35)
    local ax, ay = at(.62)
    local cx, cy = at(.84)
    local ex, ey = at(1.02)
    local mx, my = at(.5)
    pen:p({ X - 5 * q, base + 2, mx - 3 * q, my, ax, ay, mx + 3 * q, my, X + 5 * q, base + 2 }, deep)
    local function crown(far, ...)              -- the higher the further it sways
        local shape = { ... }
        WEATHER.blows(pen, o, far / 40, far * q, function() pen:e(table.unpack(shape)) end)
    end
    crown(3, ax - 20 * q - lean * 26 * q, ay + 6 * q, 30 * q, 21 * q, deep)
    crown(3.5, ax + 20 * q - lean * 14 * q, ay, 30 * q, 24 * q, leaf)
    crown(6, cx - lean * 34 * q, cy - 3 * q, 33 * q, 25 * q, leaf)
    crown(9, ex - lean * 60 * q, ey + 2 * q, 20 * q, 16 * q, mix(leaf, WHITE, night and .05 or .14))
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
    local k = g.k
    for i = 0, g.small and 3 or 7 do
        local R = dice(i * 71 + 5)
        local m = { x = R(0, w), vx = -(44 + i % 3 * 18) * k, vy = R(-12, 12) * k, sx = w + 20 * k, sway = 12 * k, every = R(1, 1.9), from = i * .3 }
        local X, Y = x - 10 * k, y + h * R(.3, .85)
        local l = 8 * big
        local cx, cy = cos(i) * l, sin(i) * l
        pen:moving(m, function()
            pen:p({ X + cx, Y + cy, X - cy * .42, Y + cx * .42, X - cx, Y - cy, X + cy * .42, Y - cx * .42 },
                  g.night and mix(LEAVES[i % 3], 0x1a2048, .62) or LEAVES[i % 3])
        end)
    end
end

local function fog(pen, o, g)
    local x, y, w, h = table.unpack(g.P.win)
    local c = mix(g.low, g.night and 0x8a90a8 or WHITE, .3)
    for _, b in ipairs({ { .9, .1, 2, .45 }, { .75, .55, 3, .6 }, { 1, .3, 1, .76 }, { .7, .8, 2, .92 } }) do
        local W = w * b[1]
        pen:moving({ x = w * b[2], vx = b[3] * 2 * g.k, sx = w + W }, function()
            pen:e(x - W * .1, y + h * b[4], W * .62, h * .13 * .95, c, .5)
        end)
    end
end

-- A flake that falls `v` a second and sways, from height `at` on.
local function flake(pen, g, i, X, at, v, r, a)
    local _, y, _, h = table.unpack(g.P.win)
    pen:moving({ y = at, vy = v, sy = h + 8 * g.k, sway = 7 * g.k, every = 5 + i % 4, from = i * .16 }, function()
        pen:c(X, y - 4 * g.k, r, WHITE, a)
    end)
end

local function snow(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local k = g.k
    for i = 0, g.small and 8 or 19 do
        local R, z = dice(i * 41 + 7), i % 3
        flake(pen, g, i, x + R(0, w), R(0, h), (z == 0 and 18 or z == 1 and 26 or 38) * k,
              (z == 0 and 1.7 or z == 1 and 2.8 or 4.4) * big, g.night and .9 or .98)
    end
    local white = g.night and 0xbcc6f0 or WHITE
    for _, d in ipairs({ { .2, .27, 21 }, { .8, .3, 17 }, { .5, .24, 10 } }) do
        pen:e(x + w * d[1], y + h, w * d[2], d[3] * k, white)
    end
end

-- A streak of rain that falls through the window, `l` long, `wide`, and leans; `v` a second, from height `at` on.
local function falling(pen, g, X, l, lean, wide, v, at, ink, a)
    local _, y, _, h = table.unpack(g.P.win)
    pen:moving({ y = at, vx = -lean * v, vy = v, sy = h + l }, function()
        X = X + lean * (h * .5 + l)
        pen:p({ X, y - l, X - lean * l, y, X - lean * l + wide, y, X + wide, y - l }, ink, a)
    end)
end

-- Rain: short thin streaks, few of them, darker than the grey light; in sleet flakes between them.
local function drizzle(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local small, sleet = g.small, o.sky == "sleet"
    local ink = g.night and 0x9fb0e6 or sleet and 0xf2f6fc or 0x4b5b76
    local num = small and 6 or 16
    for i = 0, num - 1 do
        local R = dice(i * 97 + 23)
        falling(pen, g, x + w * (i * 7 % num + R(.1, .9)) / num, h * (sleet and .16 or .1) * R(.7, 1), sleet and .2 or .08,
                (sleet and 1.9 or 2.2) * big, h * R(1.3, 1.9), h * R(0, 1.1), ink, sleet and .6 or .7)
    end
    if not sleet then return end
    for i = 0, small and 3 or 9 do
        local R = dice(i * 41 + 7)
        flake(pen, g, i, x + w * R(.03, .97), R(0, h), (34 + i % 3 * 12) * g.k, (i % 3 * 1.1 + 2) * big, .95)
    end
    pen:e(x + w * .24, y + h, w * .2, 7 * g.k, g.night and 0xbcc6f0 or WHITE, .9)
end

-- Heavy rain: long streaks close together, half of them still; water running down the pane, two drops of it
-- on their way; and in a thunderstorm a cloud lit from within, and lightning.
local BOLT = { 0, 24, 17, 24, 5, 78, 23, 78, -18, 160, -5, 98, -21, 98 }
local function downpour(pen, o, g, big)
    local x, y, w, h = table.unpack(g.P.win)
    local k, small, night, base = g.k, g.small, g.night, y + h
    local ink, lean = night and 0x9fb0e6 or 0xdfe8f8, .36
    if o.sky == "storm" then
        local X, f = x + w * (o.slow % 88 < 44 and .3 or .7), g.flash
        if not g.shine then
            pen:e(X + 6 * k, y + h * .1, w * .21, h * .16, { 0xfff3c0, mix(g.top, 0xffe08a, .5) }, .8 + .2 * f)
            pen:e(X - w * .13, y + h * .06, w * .15, h * .12, { 0xfff3c0, mix(g.top, 0xffe08a, .35) }, .7)
        end
        pen:p(from(X, y, h / 214, BOLT), LIGHTNING, .97)
    end
    local function streak(R, X, Y, l, wide, a)
        X, l = clamp(X, x + lean * l, x + w - wide), min(l, base - Y)
        pen:p({ X, Y, X - lean * l, Y + l, X - lean * l + wide, Y + l, X + wide, Y }, ink, a)
    end
    local num = small and 6 or 7
    for i = 0, num - 1 do                               -- those that stand
        local R = dice(i * 97 + 23)
        streak(R, x + w * (i + R(.1, .9)) / num, y + h * R(-.05, .62), h * R(.26, .46), 1.6 * big, .38)
    end
    for i, d in ipairs(small and { { .2, .7 }, { .74, .5 } } or { { .1, .62 }, { .36, .86 }, { .6, .5 }, { .88, .78 } }) do
        local X, l, q = x + w * d[1], h * d[2], 2.2 * big       -- the water's way, still
        pen:p({ X - q * .5, y, X + q * .5, y, X + q * 1.6, y + l * .4, X, y + l * .7, X + q, y + l, X - q, y + l, X - q * 1.4, y + l * .7, X + q * .2, y + l * .4 }, WHITE, .37)
        pen:e(X, y + l, q * 1.9, q * 2.5, WHITE, .85)
    end
    num = small and 4 or 6
    for i = 0, num - 1 do                               -- and those that fall
        local R = dice(i * 61 + 5)
        falling(pen, g, x + w * (i * 5 % num + R(.2, .9)) / num, h * R(.4, .55), lean, 3.4 * big, h * R(2, 2.7), h * R(0, 1.4), ink, .62)
    end
    for i = 0, small and 0 or 1 do                      -- on their way
        local X = x + w * (i == 0 and .2 or .69)
        pen:moving({ y = h * i * .4, vy = h * .11, sy = h + 52 * k }, function()
            pen:p({ X - big, y - 52 * k, X + big, y - 52 * k, X + 3 * big, y - 6 * k, X - 3 * big, y - 6 * k }, WHITE, .37)
            pen:e(X, y - 6 * k, 4.4 * big, 6 * big, WHITE, .9)
        end)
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
    if open and (moon or not night) then        -- (nothing in the last of the night: it isn't up yet)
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
    pen.square, pen.within = D and not D.line, g.P.win
    if D and D.line then DRESS.sky(pen, o, g) else open_sky(pen, o, g, big) end
    if D then DRESS.town(pen, o, g)
    else
        if not HEAVY[sky] and sky ~= "fog" then sea(pen, o, g, g.P.win[2] + g.P.win[4] * .7) end
        town(pen, o, g)
        tree(pen, o, g)
    end
    if D and D.line then
        if sky == "fog" then DRESS.fog(pen, o, g) end
        pen.paint = function(kind, c, a) return c == LIGHTNING and g.shine or g.pen, a > .35 and kind ~= "r" and 1 or 0 end
    end
    if sky == "wind" then leaves(pen, o, g, big)
    elseif sky == "fog" then if not (D and D.line) then fog(pen, o, g) end
    elseif sky == "snow" then snow(pen, o, g, big)
    elseif HEAVY[sky] then downpour(pen, o, g, big)
    elseif sky == "rain" or sky == "sleet" then drizzle(pen, o, g, big) end
    pen.square, pen.paint, pen.within = nil, nil, nil
end
