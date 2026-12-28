-- A look's scene: a picture of shapes by the time and the weather.
--
--   Scene(look) -> scene, or nil for a look without one
--     look   a look file's table, its "scene" the layers (looks/window.json)
--   scene:at(w, h, hour, sky, dark, clear, whole) -> a drawing's bytes for ui.pictures.put, and
--     its step: a function that moves one thing in it and answers the bytes then, or nil where
--     nothing moved; nil itself for a sky that stands still
--     hour   0 to 24, the fraction its minutes; sky a weather's word, or nil
--     dark   the look's night colours, whose words are pale
--     whole  the height of a sheet the scene is the head of, h without
--
-- A layer is { stand, shape, ... }: `stand` "wide" stretches over the width,
-- "left" and "right" keep the scene's own shape and stand at that side. A
-- shape is { colour, kind, numbers ... }, on the scene's own size; a colour a
-- name of the palettes, or two, the upper and the lower; one with a `room` is a
-- window's, whose light goes out by night. The console redraws only the shapes
-- that differ from the last ones, so what stands still is written the same
-- every time, and a step moves one thing: a cloud, now and then a star or a
-- window's light.

local KINDS = { fill = 0, circle = 2, ellipse = 3, rrect = 4, pie = 5, wave = 6, poly = 7 }

local function rgb(hex) return tonumber(hex:sub(2), 16) end
local function mix(a, b, t)
    local out = 0
    for s = 16, 0, -8 do
        local x, y = a >> s & 255, b >> s & 255
        out = out << 8 | math.floor(x + (y - x) * t + 0.5)
    end
    return out
end
local function clamp(v, lo, hi) return math.max(lo, math.min(hi, v)) end
local function thousandth(v) return math.tointeger(math.floor(clamp(v, -2, 3) * 1000 + 0.5)) end

-- What the weather makes of the sky: how much cloud, how grey, what falls.
local SKIES = {
    sunny = { 1, 0 }, ["clear-night"] = { 0, 0 }, partlycloudy = { 4, 0 }, windy = { 4, 0.1 },
    ["windy-variant"] = { 4, 0.2 }, cloudy = { 7, 0.55 }, fog = { 3, 0.7, "fog" }, rainy = { 7, 0.7, "rain" },
    pouring = { 7, 0.85, "rain" }, lightning = { 7, 0.85 }, ["lightning-rainy"] = { 7, 0.85, "rain" },
    snowy = { 6, 0.5, "snow" }, ["snowy-rainy"] = { 7, 0.6, "snow" }, hail = { 7, 0.7, "snow" },
}
-- What stands in the sky keeps to its right, past x = WORDS: the clock and the weather are left of it.
local WORDS = 500
-- Clouds: how far on their way to and fro they are at midnight, foot, size, the pixels an hour they drift.
local CLOUDS = { { 120, 232, 0.8, 14 }, { 330, 306, 1.1, 10 }, { 60, 336, 0.55, 12 }, { 250, 176, 0.5, 16 },
                 { 90, 158, 1, 9 }, { 200, 268, 1.2, 10 }, { 20, 290, 0.9, 9 } }
local STARS = { { 60, 60 }, { 150, 120 }, { 245, 46 }, { 330, 110 }, { 420, 70 }, { 500, 160 }, { 570, 60 },
                { 700, 80 }, { 770, 170 }, { 400, 260 }, { 460, 330 }, { 120, 330 } }

local STEP_PX = 0.75                -- how far the clouds go in a step, together
local STAR, ROOM = 7, 75            -- the steps from one star to the next, and from one window to the next

function Scene(look)
    local art = look and look.scene
    if not art then return nil end
    local W0, H0 = art.size[1], art.size[2]
    local pal = {}
    for name, colours in pairs(art.palettes) do
        pal[name] = {}
        for k, hex in pairs(colours) do pal[name][k] = rgb(hex) end
    end
    local self = {}
    -- the clouds' way so far, the steps, the star that is faint and the one before it, the room that is dark
    local went, turn, faint, last, out = {}, 0, nil, 1, 0

    -- `clear`: whether the words leave the left hills' trees and the sky and house on the right free
    function self:at(w, h, hour, sky, dark, clear, whole)
        local H1 = H0 * (whole or h) / h
        clear = clear or { left = true, right = true }
        local much = SKIES[sky] or { 2, 0 }
        -- the light: 0 the middle of the day, 1 the sun on the hills
        local low = clamp((math.abs(hour - 13) - 5) / 2.5, 0, 1)
        local p = {}
        for k, day in pairs(pal.day) do
            local c
            if dark then
                c = mix(pal.dusk_dark[k] or pal.night[k], pal.night[k], clamp((math.abs(hour - 13) - 6.5) / 2, 0, 1))
            else
                c = mix(day, pal.dusk[k] or day, low * 0.8)
            end
            if pal.grey[k] then c = mix(c, mix(pal.grey[k], pal.night[k], dark and 0.85 or 0), much[2]) end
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
            local two = up ~= lo
            local out = { string.pack("<BBBBBB", KINDS[kind], two and 3 or 0, 0, math.floor(alpha * 255), two and 2 or 1, #n),
                          string.pack("<i2BBB", 0, up >> 16, up >> 8 & 255, up & 255) }
            if two then out[3] = string.pack("<i2BBB", 1000, lo >> 16, lo >> 8 & 255, lo & 255) end
            for _, v in ipairs(n) do out[#out + 1] = string.pack("<i2", thousandth(v)) end
            local i = over or #shapes + 1
            shapes[i] = table.concat(out)
            over = over and i + 1
        end
        -- what a step draws again: a drawer and where its shapes begin
        local clouds, stars, windows = {}, {}, {}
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
        if dark and much[1] < 6 then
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
        if much[1] < 7 and clear.right then
            put(dark and 1 or 1 - much[2] * 0.6, "sun", "right", "circle", { x, y, dark and 40 or 44 })
            if dark then            -- a crescent: the sky's own colours over the rest of it
                local function sky_at(v) return mix(p.sky, p.horizon, clamp(v / (H0 * 0.86), 0, 1)) end
                put(1, { sky_at(y - 50), sky_at(y + 34) }, "right", "circle", { x - 20, y - 9, 37 })
            end
        end
        for i = 1, clear.right and much[1] or 0 do
            alive(clouds, function()
                local c = CLOUDS[i]
                local k = c[3]
                local from, way = WORDS + 98 * k, W0 + 40 - WORDS - 98 * k      -- there and back
                local cx = from + way - math.abs((c[1] + hour * c[4] + (went[i] or 0)) % (2 * way) - way)
                for _, d in ipairs({ { -62, 26 }, { -18, 46 }, { 34, 34 }, { 74, 20 } }) do
                    put(1, { "cloud", "cloud_foot" }, "right", "pie", { cx + d[1] * k, c[2], d[2] * k, 180, 360 })
                end
                put(1, "cloud_foot", "right", "rrect", { cx - 98 * k, c[2] - 6 * k, 202 * k, 6 * k, 3 * k })
            end)
        end
        for _, layer in ipairs(art.layers) do
            for _, sh in ipairs(clear[layer.stand] == false and {} or layer.shapes) do
                local function draw() put(sh.a or 1, dark and sh.room == out and "unlit" or sh.c, layer.stand, sh.k, sh.at) end
                if sh.room and dark then alive(windows, draw) else draw() end
            end
        end
        if much[3] == "rain" or much[3] == "snow" then
            for i = 0, 27 do
                local fx, fy = (i * 311 + 40) % W0, (i * i * 47 + i * 89 + 30) % (H0 - 80)
                if much[3] == "snow" then put(0.9, "fall", "wide", "circle", { fx, fy, 2 + i % 3 })
                else put(0.55, "fall", "wide", "poly", { fx, fy, fx + 2, fy, fx - 5, fy + 26, fx - 7, fy + 26 }) end
            end
        elseif much[3] == "fog" then
            put(0.45, "cloud", "wide", "rrect", { 0, 300, W0, 300 })
        end
        local g = p.ground
        local head = "MSHP\1" .. string.char(g >> 16, g >> 8 & 255, g & 255)
        local function bytes() return head .. table.concat(shapes) end
        if much[3] == "rain" or much[3] == "snow" or #clouds + #stars + #windows == 0 then return bytes() end
        return bytes(), function()
            turn = turn + 1
            if #windows > 0 and turn % ROOM == 0 then
                out = (out + 1) % 4
                for _, w in ipairs(windows) do again(w) end
            elseif #stars > 0 and turn % STAR == 0 then
                local i = faint                 -- it is bright again, then the next is faint
                if i then last, faint = i, nil else i = (last + 4) % #stars + 1; faint = i end
                again(stars[i])
            elseif #clouds > 0 then
                local i = turn % #clouds + 1
                went[i] = (went[i] or 0) + STEP_PX * #clouds
                again(clouds[i])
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
