-- The theme's scene: a picture of shapes by the time and the weather.
--
--   Scene(look) -> scene, or nil for a theme whose page has none
--     look   how Home stands in the theme (`Look`): `scene` its picture, and where
--            Home knows nothing of the theme a plain one of its `colors`
--   scene:at(w, h, hour, sky, dark, clear, whole) -> a drawing's bytes for ui.pictures.put, and
--     its step: a function that moves one thing in it and answers the bytes then, or nil where
--     nothing moved; nil itself for a sky that stands still
--     hour   0 to 24, the fraction its minutes; sky a weather's word, or nil
--     dark   the theme's night colours, whose words are pale
--     whole  the height of a sheet the scene is the head of, h without
--
-- A layer is { stand =, shapes = }: `stand` "wide" stretches over the width, "left" and "right"
-- keep the scene's own shape and stand at that side. A shape is { colour, kind, numbers ..., more },
-- on the scene's own size: a colour a name of the palettes, or two, the upper and the lower; the
-- kinds of KINDS, a circle of more than three numbers being as many circles, and "trees", slender
-- ones by their middles and half their sizes, each of the colour, the same with a "d" behind it for
-- its shaded side, and "trunk", and "window", a rectangle of `pane` over `window` in a frame of the
-- colour, with a cross and a sill, whose light alone is the room's; and in `more`, which may be left out, `a` how solid it is and `room` the place on
-- Home of the room whose light it shows. By night a room that is dark has the colour `off`
-- ("unlit" where it names none, and false for a shape that is only there with the light), and one
-- without a lamp goes dark now and then.
--
-- A layer may be there only at some `hours`, { from, to } by the clock and over midnight too, and
-- only in some weathers, `sky`, a list of the words of SKIES. What is alive in it has `frames`
-- beside its shapes, lists of shapes shown in turn, each for `pace` steps, or `pools`, { x, y, half
-- the width, half the height }, puddles in which the drops make rings. A scene whose `sky` is
-- false has no sun, clouds, stars or rain of its own: its layers show the sky, as through a window.
--
-- The palettes: `day` names every colour; `night`, `dusk` and `dusk_dark` say what is other then;
-- `cloudy`, `rain`, `storm` (what is other than in the rain), `snow`, `sleet` and `fog` under those skies,
-- each by night with `_dark`, and `grey` for one of them that has none.
--
-- The console redraws only the place of the shapes that differ from the last ones, so what stands
-- still is written the same every time, and a step moves one thing: a frame, now and then a star or a
-- window's light. Clouds and what falls move by themselves (PEN.move).

local function rgb(hex) return tonumber(hex:sub(2), 16) end
local mix, clamp, shape = PEN.mix, PEN.clamp, PEN.shape
local function drawing(ground, shapes) return PEN.drawing(ground, table.concat(shapes)) end

-- What the weather makes of the sky: how many clouds, how grey, and then what the day is under a
-- closed sky, which has no sun, moon or stars: a palette of the theme's own, and what the sky does.
local SKIES = {
    sunny = { 1, 0 }, ["clear-night"] = { 0, 0 }, partlycloudy = { 4, 0 }, windy = { 4, 0.1 },
    ["windy-variant"] = { 4, 0.2 }, cloudy = { 7, 1, "cloudy" }, fog = { 0, 1, "fog" }, rainy = { 5, 1, "rain" },
    pouring = { 0, 1, "storm" }, lightning = { 0, 1, "storm" }, ["lightning-rainy"] = { 0, 1, "storm" },
    snowy = { 5, 1, "snow" }, ["snowy-rainy"] = { 5, 1, "sleet" }, hail = { 0, 1, "storm" },
}
-- What falls: streaks, flakes, or both, and which skies have lightning.
local FALLS = { rainy = "rain", pouring = "pour", ["lightning-rainy"] = "pour", snowy = "snow", ["snowy-rainy"] = "sleet", hail = "hail" }
local BOLTS = { lightning = true, ["lightning-rainy"] = true }
-- A cloud's place in the closed sky over the house: middle, height, half its width and its height.
local BANK = { { 520, 92, 70, 34 }, { 590, 100, 80, 44 }, { 672, 96, 88, 40 }, { 764, 104, 92, 48 },
               { 556, 132, 62, 30 }, { 636, 146, 84, 40 }, { 728, 142, 78, 36 }, { 800, 156, 70, 40 } }
local BOLT = { 0, 0, 30, 0, 8, 92, 40, 92, -34, 236, -10, 124, -38, 124 }
-- What stands in the sky keeps to its right, past x = WORDS: the clock and the weather are left of it.
local WORDS = 500
-- Clouds: how far on their way to and fro they are at midnight, foot, size, the pixels an hour they drift.
local CLOUDS = { { 120, 232, 0.8, 14 }, { 330, 306, 1.1, 10 }, { 60, 336, 0.55, 12 }, { 250, 176, 0.5, 16 },
                 { 90, 158, 1, 9 }, { 200, 268, 1.2, 10 }, { 20, 290, 0.9, 9 } }
local STARS = { { 60, 60 }, { 150, 120 }, { 245, 46 }, { 330, 110 }, { 420, 70 }, { 500, 160 }, { 570, 60 },
                { 700, 80 }, { 770, 170 }, { 400, 260 }, { 460, 330 }, { 120, 330 } }

-- What stands for a theme that brings no scene: a wall in its own colours, and on it the light of
-- a window, which goes over from the morning to the evening, longer the lower the sun, and fainter
-- under a grey sky. By night it is the moon's. Nothing in it moves by itself.
local LIGHT = 320                   -- the width it keeps at the right, on a height of 600
-- its leaves: where each grows from the foot, and its tip from there
local TWIG = { { 31, 40, 44, -30 }, { 27, 70, -46, -34 }, { 23, 100, 46, -40 }, { 18, 130, -46, -36 },
               { 14, 160, 40, -40 }, { 12, 185, -34, -40 }, { 10, 205, 8, -46 } }
local function plain(c)
    local ground, soft, ink = c.panel, c.accent, c.ink
    local pale = ground >> 8 & 255 > 127
    local wall = mix(ground, soft, pale and 0.13 or 0.1)
    local light = pale and mix(ground, 0xffffff, 0.65) or mix(wall, mix(soft, ink, 0.5), 0.2)
    local self = {}
    function self:at(w, h, hour, sky, dark, clear, whole)
        local tall = whole or h
        local out = { shape("rrect", 1, wall, ground, { 0, 0, 1, h * 0.94 / tall, 0 }) }
        if clear and not clear.right then return drawing(ground, out) end
        local grey = SKIES[sky] and SKIES[sky][2] or 0
        -- the way of the sun, or of the moon by night: -1 where it rises, 1 where it sets
        local way = clamp(dark and ((hour - 19) % 24) / 6 - 1 or (hour - 13) / 6, -1, 1)
        local s = h / 600
        local lean, high = -0.42 * way, 104 - 22 * way * way    -- how far it leans, a pane's height
        local x0, y0 = w / s - 158 - lean * 175, 330 - high * 1.5
        local function put(alpha, up, lo, points)       -- pairs, from the light's upper middle
            local n = {}
            for i = 1, #points, 2 do
                local x, y = points[i], points[i + 1]
                n[i], n[i + 1] = (x0 + x + lean * y) * s / w, (y0 + y + 0.1 * x) * s / tall
            end
            out[#out + 1] = shape("poly", alpha * (1 - grey * 0.7), up, lo, n)
        end
        for grow = 3, 0, -3 do                          -- its soft edge, then the light
            for i = 0, 5 do
                local x, y = i % 2 * 84 - 80, i // 2 * (high + 8)
                put(grow > 0 and 0.35 or 0.85, light, mix(light, wall, 0.08 + 0.15 * (i // 2)),
                    { x - grow, y - grow, x + 76 + grow, y - grow, x + 76 + grow, y + high + grow, x - grow, y + high + grow })
            end
        end
        -- the shadow of a twig in it
        local shade = mix(light, wall, 0.9)
        local foot = 3 * high + 16
        put(0.8, shade, shade, { 34, foot, 38, foot, 14, foot - 150, 10, foot - 210, 12, foot - 150 })
        for _, l in ipairs(TWIG) do
            local x, y, dx, dy = l[1], foot - l[2], l[3], l[4]      -- where it grows, and its tip from there
            local mx, my, ox, oy = x + dx * 0.45, y + dy * 0.45, -dy * 0.24, dx * 0.24
            put(0.8, shade, shade, { x, y, mx + ox, my + oy, x + dx, y + dy, mx - ox, my - oy })
        end
        return drawing(ground, out)
    end
    function self:keeps(h) return LIGHT * h // 600 end
    return self
end

local BOLT_STAYS = 60               -- the steps until the lightning stands at its other place
local DRIFT = 1.5                   -- how far a cloud goes in a second
local STAR, ROOM = 7, 75            -- the steps from one star to the next, and from one window to the next

-- The pictures that are drawn rather than listed: a theme's `scene` may be the name of one, a
-- function of `look` whose answer has `at` and `keeps` as this file's scenes do.
PICTURES = { plain = function(look) return plain(look.colors) end }

-- How Home stands in the theme on now: looks/<its name>.json, read while it is on, and its `colors`,
-- which are all there is for a theme Home knows nothing of. In it, and each may be left out: `edge`,
-- `gap` and `pad`, the page's margins on a large glass, in pixels at 1x; `keys`, the round of a key on
-- no card; `shares`, the parts' heights by name; `here`, "dots" or "name", how the bar says where one
-- is; `chip` and `loud`, two small words of the music; `scene`, the picture behind the clock, as
-- Scene reads it, or "room", Moy's room; and `dress`, the room in the theme's style (dress.lua).
local PANEL, ACCENT, INK = 0, 4, 11     -- theme.token's
-- The console's 64 colours, which a theme may name by their numbers.
local COLOURS = "0000001828527b2452008652ad51315a554ac6c3c6fff3efff004affa200ffef2100e73129aeff84759cff75adffcfad"
    .. "e7a2a5e7baa5e7d3a5ade7a5a5e7d6a5d3e7a5b6e7b5a2e7dea2e7e7a2cee7a2b5a5e7e78c694aad8e7b635129cebe9c"
    .. "52714252382984796b9c926be75929e79a29d6e32931e32929e38c29e3e7298ae7522ce7a52ce7e72cc6e72c7b73e329"
    .. "dee3f7adb6c6848a9c5a5d6be7dfd68c867b393c42292829632c29634929296552295563293c63422c63632c63632c42"
function Look()
    local look = JSON.read(read("looks/" .. theme.name() .. ".json")) or {}
    local function colour(role)
        local v = theme.token(role) or 0
        return v > 0xffffff and v & 0xffffff or tonumber(COLOURS:sub(6 * v + 1, 6 * v + 6), 16)
    end
    look.colors = { panel = colour(PANEL), accent = colour(ACCENT), ink = colour(INK) }
    return look
end

function Scene(look)
    if type(look.scene) == "string" and PICTURES[look.scene] then return PICTURES[look.scene](look) end
    if not look.scene then              -- none where the theme says other things of the page alone
        for k in pairs(look) do if k ~= "colors" then return nil end end
    end
    if type(look.scene) ~= "table" then return plain(look.colors) end
    local art = look.scene
    local W0, H0 = art.size[1], art.size[2]
    local pal = {}
    for name, colours in pairs(art.palettes) do
        pal[name] = {}
        for k, v in pairs(colours) do pal[name][k] = type(v) == "string" and rgb(v) or v end
    end
    -- a theme says of the other hours and of a grey sky what it likes
    pal.night = pal.night or pal.day
    pal.dusk, pal.dusk_dark, pal.grey = pal.dusk or {}, pal.dusk_dark or {}, pal.grey or {}
    if pal.storm then                   -- which says what it has other than rain
        for k, v in pairs(pal.rain or {}) do pal.storm[k] = pal.storm[k] or v end
    end
    pal.storm, pal.sleet = pal.storm or pal.rain, pal.sleet or pal.snow
    local layers = {}
    for i, layer in ipairs(art.layers) do
        local function read(list)
            local out = {}
            for _, sh in ipairs(list or {}) do
                local more = type(sh[#sh]) == "table" and table.remove(sh) or {}
                local c, k, off = sh[1], sh[2], more.off
                local function one(colour, kind, ...)
                    out[#out + 1] = { c = colour, k = kind, at = { ... }, a = more.a or 1, room = more.room, off = off == nil and "unlit" or off }
                end
                if k == "trees" then
                    for i = 3, #sh, 4 do
                        local x, y, rx, ry = table.unpack(sh, i, i + 3)
                        one("trunk", "rrect", x - 1.6, y + ry - 6, 3.2, 14, 1)
                        one(c .. "d", "ellipse", x, y, rx, ry)
                        one(c, "ellipse", x - rx * 0.22, y + 1, rx * 0.72, ry - 3)
                    end
                elseif k == "window" then           -- its light, and round it a frame, a cross and a sill
                    local x, y, w, h = table.unpack(sh, 3)
                    local lit = more.room
                    more.room = nil
                    one(c, "rrect", x - 1.6, y - 1.6, w + 3.2, h + 3.2, 0.5)
                    more.room, off = lit, { "unlit", "sky" }
                    one({ "pane", "window" }, "rrect", x, y, w, h, 0)
                    more.room, off = nil, nil
                    one(c, "rrect", x + w / 2 - 0.7, y, 1.4, h, 0)
                    one(c, "rrect", x, y + h * 0.42, w, 1.4, 0)
                    one(c, "rrect", x - 3, y + h + 1, w + 6, 2.4, 0.5)
                elseif k == "circle" then
                    for i = 3, #sh, 3 do one(c, k, table.unpack(sh, i, i + 2)) end
                else
                    one(c, k, table.unpack(sh, 3))
                end
            end
            return out
        end
        if layer.pools then
            layer.shapes, layer.frames = {}, { {}, {}, {} }
            for i, q in ipairs(layer.pools) do
                layer.shapes[i] = { "puddle", "ellipse", table.unpack(q) }
                for k, frame in ipairs(i < 3 and layer.frames or {}) do     -- a ring in two of them, and it grows
                    local x, y, r = q[1] + 9, q[2], q[3] * ({ 0.2, 0.37, 0.55 })[(i + k) % 3 + 1]
                    frame[#frame + 1] = { "ring", "ellipse", x, y, r, r * 0.155 }
                    frame[#frame + 1] = { "puddle", "ellipse", x, y, r - 3, r * 0.155 - 1.2 }
                end
            end
        end
        local one = { stand = layer.stand, hours = layer.hours, shapes = read(layer.shapes), pace = layer.pace or 4, at = 0 }
        if layer.sky then
            one.sky = {}
            for _, word in ipairs(layer.sky) do one.sky[word] = true end
        end
        for k, frame in ipairs(layer.frames or {}) do       -- of as many shapes each, for a step to be one place
            one.frames = one.frames or {}
            one.frames[k] = read(frame)
            one.most = math.max(one.most or 0, #one.frames[k])
        end
        layers[i] = one
    end
    local function there(layer, clock, sky, clear)
        local from, to = 0, 24
        if layer.hours then from, to = layer.hours[1], layer.hours[2] end
        local now = from <= to and clock >= from and clock < to or from > to and (clock >= from or clock < to)
        return now and (not layer.sky or layer.sky[sky or ""]) and clear[layer.stand] ~= false
    end
    local self = {}
    -- the steps, the star that is faint and the one before it, the room that is dark
    local turn, faint, last, out = 0, nil, 1, 0

    -- `clear`: whether the words leave the left hills' trees and the sky and house on the right
    -- free, `lit`: whether the light is on in each of Home's rooms that has one, `clock`: the
    -- real hour, and `sun`: the hour by the sun, where the light is another's
    function self:at(w, h, hour, sky, dark, clear, whole)
        local H1 = H0 * (whole or h) / h
        clear = clear or { left = true, right = true }
        local lit = clear.lit or {}
        local much = SKIES[sky] or { 2, 0 }
        local open = art.sky ~= false           -- the sky is the scene's own
        -- the light: 0 the middle of the day, 1 the sun on the hills
        local low = clamp((math.abs(hour - 13) - 5) / 2.5, 0, 1)
        local by_day, by_night = pal[much[3]] or {}, pal[(much[3] or "") .. "_dark"] or {}
        local p = {}
        for k, day in pairs(pal.day) do
            local c
            if dark then
                c = mix(pal.dusk_dark[k] or pal.night[k], pal.night[k], clamp((math.abs(hour - 13) - 6.5) / 2, 0, 1))
            else
                c = mix(day, pal.dusk[k] or day, low * 0.8)
            end
            local own = dark and by_night[k]
            local v = own or by_day[k] or pal.grey[k]
            if v then c = mix(c, dark and not own and mix(v, pal.night[k], 0.85) or v, much[2] - ((dark or much[3] == "storm") and 0 or low * 0.25)) end
            p[k] = c
        end
        local s = h / H0
        local shapes, over = {}, nil        -- `over`: where a step writes, over what stood there
        local function put(alpha, colour, stand, kind, at)
            local up, lo = colour, colour
            if type(colour) == "table" then up, lo = colour[1], colour[2] end
            up, lo = p[up] or up, p[lo] or lo
            local n = {}
            local shift = stand == "right" and w - W0 * s or 0
            local function X(x) return (stand == "wide" and x / W0) or (x * s + shift) / w end
            if kind == "ellipse" or kind == "circle" or kind == "pie" then
                n = { X(at[1]), at[2] / H1, kind == "ellipse" and at[3] * s / w or at[3] / H1 }
                if kind == "ellipse" then n[4] = at[4] / H1 end
                if kind == "pie" then n[4], n[5] = at[4] / 1000, at[5] / 1000 end
            elseif kind == "rrect" then
                n = { X(at[1]), at[2] / H1, stand == "wide" and at[3] / W0 or at[3] * s / w, at[4] / H1, (at[5] or 0) / H1 }
            else
                for i, v in ipairs(at) do n[i] = i % 2 == 1 and X(v) or v / H1 end
            end
            local i = over or #shapes + 1
            shapes[i] = shape(kind, alpha, up, lo, n)
            over = over and i + 1
        end
        -- the shapes `draw` puts, which move by themselves over the house, `m` (PEN.move) in the scene's units
        local function moving(m, draw)
            local at = #shapes + 1
            shapes[at] = ""
            draw()
            for _, k in ipairs({ "x", "vx", "sx", "sway" }) do m[k] = m[k] and m[k] * s / w end
            for _, k in ipairs({ "y", "vy", "sy" }) do m[k] = m[k] and m[k] / H1 end
            shapes[at] = PEN.move(#shapes - at, m)
        end
        -- what a step draws again: a drawer and where its shapes begin
        local stars, windows, frames, bolt = {}, {}, {}, {}
        local function alive(list, draw)
            list[#list + 1] = { #shapes + 1, draw }
            draw()
        end
        local function again(one)
            over = one[1]
            one[2]()
            over = nil
        end

        put(1, { "sky", "horizon" }, "wide", "rrect", { 0, 0, W0, H0 * 0.86 })
        local kind, falls = open and much[3], open and FALLS[sky]
        local storm = kind == "storm"
        self.pale = storm and not dark and (p.sky >> 16) * 3 + (p.sky >> 8 & 255) * 6 + (p.sky & 255) < 1200
        if open and dark and not kind then
            for i, st in ipairs(STARS) do
                alive(stars, function()
                    put(i == faint and 0.2 or i % 3 == 0 and 0.9 or 0.55, "star", "wide", "circle", { st[1], st[2], i % 4 == 0 and 2.4 or 1.7 })
                end)
            end
        end
        -- the sun from the hills on the left to those on the right, the moon by night
        local t = dark and ((hour - 18) % 24) / 13 or (hour - 5.5) / 15
        t = clamp(t, 0.02, 0.98)
        local x, y = WORDS + 48 + 222 * t, 400 - (dark and 270 or 250) * math.sin(math.pi * t)
        if open and not kind and clear.right then
            put(dark and 1 or 1 - much[2] * 0.6, "sun", "right", "circle", { x, y, dark and 40 or 44 })
            if dark then            -- a crescent: the sky's own colours over the rest of it
                local function sky_at(v) return mix(p.sky, p.horizon, clamp(v / (H0 * 0.86), 0, 1)) end
                put(1, { sky_at(y - 50), sky_at(y + 34) }, "right", "circle", { x - 20, y - 9, 37 })
            end
        end
        -- a closed sky: one cover from side to side, and over the house, away from the words, its clouds
        local deep = kind and p.deep or kind and mix(p.cloud_foot, pal.night.sky, 0.5)
        if storm then                           -- dark from side to side, darkest above
            for i, y in ipairs({ 40, 130 }) do
                put(1, { mix(deep, p.sky, i * 0.3), "horizon" }, "wide", "wave",
                    { 0, y, W0 * 0.2, y + 22, W0 * 0.45, y - 10, W0 * 0.7, y + 18, W0, y - 4 })
            end
            local lit = BOLTS[sky] and clear.right
            for i, b in ipairs(clear.right and BANK or {}) do
                local up = lit and i % 3 ~= 1 and mix(p.sky, 0xfbeeb8, 0.8) or mix(deep, p.sky, 0.7)
                put(1, { up, mix(lit and mix(deep, 0xc9b27c, 0.25) or deep, p.sky, 0.1 * (i % 3)) }, "right", "ellipse", { b[1], b[2] + 6, b[3], b[4] })
            end
        elseif kind and kind ~= "fog" then
            for i, y in ipairs({ 40, 128, 216 }) do
                put(1, { mix(mix(p.sky, p.horizon, y / 520), i % 2 == 1 and p.cloud or p.sky, 0.3), "horizon" }, "wide", "wave",
                    { 0, y, W0 * 0.2, y + 26, W0 * 0.45, y - 12, W0 * 0.7, y + 22, W0, y - 4 })
            end
        end
        if open and clear.right and BOLTS[sky] then
            alive(bolt, function()
                local n = {}
                for i, v in ipairs(BOLT) do n[i] = v + (i % 2 == 1 and (self.struck and 742 or 590) or 150) end
                put(1, { 0xffffff, 0xffe58a }, "right", "poly", n)
            end)
        end
        for i = 1, open and clear.right and much[1] or 0 do
            local c = CLOUDS[i]
            local k = c[3]
            local way = W0 + 40 - WORDS - 98 * k            -- there and back
            local cx = WORDS + 98 * k + way / 2
            moving({ sway = way / 2, every = 2 * way / DRIFT, from = c[1] / way }, function()
                for _, d in ipairs({ { -62, 26 }, { -18, 46 }, { 34, 34 }, { 74, 20 } }) do
                    put(1, { "cloud", "cloud_foot" }, "right", "pie", { cx + d[1] * k, c[2], d[2] * k, 180, 360 })
                end
                put(1, "cloud_foot", "right", "rrect", { cx - 98 * k, c[2] - 6 * k, 202 * k, 6 * k, 3 * k })
            end)
        end
        for _, layer in ipairs(layers) do
            local shows = there(layer, clear.clock or hour, sky, clear)
            for _, sh in ipairs(shows and layer.shapes or {}) do
                local function draw()
                    local on, c, a = lit[sh.room or 0], sh.c, sh.a
                    if on == nil then on = sh.room ~= out end
                    if dark and sh.room and not on then c, a = sh.off or c, sh.off and a or 0 end
                    local at, k = sh.at, sh.k
                    if storm and k == "ellipse" and at[4] > 2.2 * at[3] then    -- a slender tree leans in the wind
                        local x, y, rx, ry = at[1], at[2] + at[4], at[3] * 1.08, at[4] * 1.96
                        local function side(v, wide) return x - 0.34 * v * v * ry + wide * rx, y - v * ry end
                        k, at = "poly", { x, y }
                        for _, q in ipairs({ { 0.22, 0.8 }, { 0.5, 1 }, { 0.78, 0.72 }, { 1, 0 }, { 0.78, -0.72 }, { 0.5, -1 }, { 0.22, -0.8 } }) do
                            at[#at + 1], at[#at + 2] = side(q[1], q[2])
                        end
                    end
                    put(a, c, layer.stand, k, at)
                end
                if dark and sh.room and lit[sh.room] == nil then alive(windows, draw) else draw() end
            end
            if shows and layer.frames then
                alive(frames, function()
                    local now = layer.frames[layer.at % #layer.frames + 1]
                    for k = 1, layer.most do
                        local sh = now[k] or now[#now]
                        put(now[k] and sh.a or 0, sh.c, layer.stand, sh.k, sh.at)
                    end
                end)
                frames[#frames].layer = layer
            end
        end
        if kind == "fog" then
            for i, y in ipairs({ 335, 420, 490 }) do     -- thicker the lower
                put(0.22 + i * 0.1, mix(p.cloud, p.horizon, i % 2 * 0.5), "wide", "wave",
                    { 0, y, W0 * 0.25, y - 20, W0 * 0.55, y + 16, W0 * 0.8, y - 14, W0, y + 6 })
            end
        end
        -- What falls: behind the words it is still, over the house it falls, a streak `v` a second.
        local function streaks(R, x0, x1, n, l, lean, wide, alpha, y0, y1, v)
            local stand, slant, broad = v and "right" or "wide", lean, wide
            if not v then slant, broad = lean * s * W0 / w, wide * s * W0 / w end
            for i = 1, n do
                local X, m = x0 + (x1 - x0) * clamp((i - R(0.1, 0.9)) / n, 0, 1), l * R(0.7, 1)
                local function streak(Y)
                    put(alpha, "fall", stand, "poly", { X, Y, X + broad, Y, X + broad - m * slant, Y + m, X - m * slant, Y + m })
                end
                if v then
                    local fast = v * R(0.85, 1.15)
                    X = X + lean * (y1 - y0) / 2
                    moving({ y = R(0, y1 - y0 + m), vx = -lean * fast, vy = fast, sy = y1 - y0 + m }, function() streak(y0 - m) end)
                else
                    streak(R(y0, y1 - m))
                end
            end
        end
        local function flakes(R, x0, x1, n, big, y0, y1, v)
            for i = 1, n do
                local X, Y, r = R(x0, x1), R(0, y1 - y0), (i % 3 + 1) * 1.5 * big
                local function flake(y) put(0.95, p.flake and "flake" or "fall", v and "right" or "wide", "circle", { X, y, r }) end
                if v then
                    moving({ y = Y, vy = v * (2 + i % 3), sy = y1 - y0 + 2 * r, sway = 6, every = 5 + i % 4, from = i * 0.16 },
                           function() flake(y0 - r) end)
                else
                    flake(y0 + Y)
                end
            end
        end
        if falls then
            local R, x1, y0 = PEN.dice(3), clear.right and W0 * 0.62 or W0 - 8, 40
            if falls == "rain" then streaks(R, 8, x1, 26, 26, 0.12, 1.6, 0.75, y0, 500)
            elseif falls == "pour" then streaks(R, 30, x1, 30, 130, 0.42, 1.8, 0.24, y0, 570)
            elseif falls == "snow" then flakes(R, 8, x1, 40, 0.8, y0, 500)
            elseif falls == "sleet" then
                flakes(R, 8, x1, 10, 1, y0, 500)
                streaks(R, 8, x1, 24, 44, 0.24, 1.8, 0.7, y0, 500)
            else flakes(R, 8, x1, 26, 0.9, y0, 540) end
            R = PEN.dice(97)
            local xa, xb = WORDS + 24, W0 - 4
            if not clear.right then
            elseif falls == "rain" then streaks(R, xa, xb, 20, 28, 0.12, 1.7, 0.8, 0, H0, 700)
            elseif falls == "pour" then streaks(R, xa + 100, xb + 60, 14, 130, 0.42, 3.2, 0.5, 0, H0, 1100)
            elseif falls == "snow" then flakes(R, xa, xb, 32, 1.15, 0, H0, 14)
            elseif falls == "sleet" then
                flakes(R, xa, xb, 8, 1.1, 0, H0, 28)
                streaks(R, xa, xb, 16, 50, 0.24, 2, 0.75, 0, H0, 800)
            else flakes(R, xa, xb, 26, 1, 0, H0, 45) end
        end
        local function bytes() return drawing(p.ground, shapes) end
        if #frames + #bolt + #stars + #windows == 0 then return bytes() end
        -- a step, four a second at most: the frames that are due, or on every other one the sky's
        local beat = 0
        return bytes(), function()
            beat = beat + 1
            if #bolt > 0 and beat % BOLT_STAYS == 0 then
                self.struck = not self.struck
                again(bolt[1])
                return bytes()
            end
            for _, one in ipairs(frames) do
                if beat % one.layer.pace == 0 then
                    one.layer.at = one.layer.at + 1
                    again(one)
                    return bytes()
                end
            end
            if beat % 2 == 0 then return nil end
            turn = turn + 1
            if #windows > 0 and turn % ROOM == 0 then
                out = (out + 1) % 4
                for _, w in ipairs(windows) do again(w) end
            elseif #stars > 0 and turn % STAR == 0 then
                local i = faint                 -- it is bright again, then the next is faint
                if i then last, faint = i, nil else i = (last + 4) % #stars + 1; faint = i end
                again(stars[i])
            else
                return nil
            end
            return bytes()
        end
    end

    -- The room the house and the sun take at the right of a scene `h` high.
    function self:keeps(h) return (W0 - WORDS) * h // H0 end
    return self
end
