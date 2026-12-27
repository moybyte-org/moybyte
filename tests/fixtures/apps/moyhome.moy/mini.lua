-- A look as a small live picture of this home's own page: its colours, its
-- scene and the parts where they stand, as a drawing's bytes.
--
--   Mini(look, dark, w, h, pw, ph) -> a sheet of w x h pixels at 1x, shown pw x ph pixels large or about it:
--                                    a line thinner than a pixel there is one
--     m:box(x, y, w, h, r, colour), m:disc(x, y, r, colour)
--     m:say(x, y, size, align, colour, text, book)   y its baseline, align 0 from x, 1 about it, 2 up to it
--     m:lay(drawing)                   another drawing's shapes under what follows
--     m:part(id, x, y, w, h, s, have)  a part of parts.lua, with what it shows now
--     m:bytes()                        for ui.pictures.put
--
-- A colour is a role of the look, or "#rrggbb".

local BOLD, BOOK = 4, 5                 -- the outline faces (native/moy_gfx/moy_path.h)

function Mini(look, dark, W, H, pw, ph)
    local own = look.look
    local by = own[dark and "dark" or "light"] or {}
    local c = look.colors[dark and "dark" or "light"]
    local m, shapes = { rules = own.cards == "rules" }, {}
    local function put(kind, colour, ...)
        local hex, n = tonumber((c[colour] or colour):sub(2), 16), { ... }
        local out = { string.pack("<BBBBBBi2BBB", kind, 0, 0, 255, 1, #n, 0, hex >> 16, hex >> 8 & 255, hex & 255) }
        for i, v in ipairs(n) do out[i + 1] = string.pack("<i2", math.floor(v + 0.5)) end
        shapes[#shapes + 1] = table.concat(out)
    end
    local function X(v) return v * 1000 / W end
    local function Y(v) return v * 1000 / H end
    local thin_w, thin_h = math.ceil(700 / pw), math.ceil(700 / ph)
    function m:box(x, y, w, h, r, colour)
        put(4, colour, X(x), Y(y), math.max(X(w), thin_w), math.max(Y(h), thin_h), Y(r))
    end
    -- A plate's outline over it, a line on each side of it, its round corners open.
    function m:frame(x, y, w, h, r, t, colour)
        r = r > 2 and r or 0
        m:box(x + r, y, w - 2 * r, t, 0, colour)
        m:box(x + r, y + h - t, w - 2 * r, t, 0, colour)
        m:box(x, y + r, t, h - 2 * r, 0, colour)
        m:box(x + w - t, y + r, t, h - 2 * r, 0, colour)
    end
    -- The same in dashes, four to a side.
    function m:dashes(x, y, w, h, r, t, colour)
        local a, b = (w - 2 * r) / 6.4, (h - 2 * r) / 6.4
        for i = 0, 3 do
            local dx, dy = x + r + i * a * 1.8, y + r + i * b * 1.8
            m:box(dx, y, a, t, 0, colour)
            m:box(dx, y + h - t, a, t, 0, colour)
            m:box(x, dy, t, b, 0, colour)
            m:box(x + w - t, dy, t, b, 0, colour)
        end
    end
    function m:disc(x, y, r, colour) put(2, colour, X(x), Y(y), Y(r)) end
    -- `face` "book" light, "bold" heavy: words a look sets in capitals; none, heavy and as they are.
    function m:say(x, y, size, align, colour, text, face)
        if own.caps and face then text = text:upper() end
        local cs = {}
        for ch in text:gmatch("[%z\1-\x7f\xc2-\xf4][\x80-\xbf]*") do
            local a, b = ch:byte(1, 2)
            if #cs < 40 then cs[#cs + 1] = #ch == 1 and a or a < 0xc4 and (a & 31) << 6 | b & 63 or 63 end
        end
        if #cs > 0 then put(8, colour, X(x), Y(y), Y(size), align, face == "book" and BOOK or BOLD, table.unpack(cs)) end
    end
    function m:lay(drawing) shapes[#shapes + 1] = drawing:sub(9) end

    -- A button's plate, its words on it.
    local function key(x, y, w, h, kind, text)
        local b = own.buttons[kind] or {}
        local paint = by.buttons and by.buttons[kind] or { fill = "accent", ink = "selection_ink", border = { 0 } }
        local line = paint.border[1] > 0 and math.max(1.2, paint.border[1] / 2) or 0
        local r = b.shape == "circle" and h / 2 or b.r or own.key_r or 4
        m:box(x, y, w, h, r, paint.fill)
        if line > 0 then m:frame(x, y, w, h, r, line, paint.border[2]) end
        if text then m:say(x + w / 2, y + h / 2 + 5, 14, 1, paint.ink, text, "bold") end
        return paint.ink
    end
    local function card(x, y, w, h)
        if m.rules then return end
        m:box(x, y, w, h, own.card_r, "edge")
        m:box(x + 0.6, y + 0.6, w - 1.2, h - 1.2, own.card_r - 0.6, "surface")
    end

    local draw = {}
    function draw.clock(x, y, w, h, s, have)
        local em = display_scale(w, h - 28, 40, have.scene and 9 or 10) * 15 / FS
        local top = y + (h - em * 0.73 - 24) / 2
        m:say(x, top + em * 0.73, em, 0, "ink", s.time ~= "" and s.time or "--:--")
        m:say(x, top + em * 0.73 + 22, 13, 0, "ink", s.date, "book")
    end
    function draw.weather(x, y, w, h, s, have)
        local em = display_scale(w // 2, h, 40, have.scene and 6 or 8) * 15 / FS
        local mid = have.scene and y + 28 or y + h / 2
        local now = s.sky_now ~= "" and s.sky_now or "--"
        m:say(x, mid + em * 0.36, em, 0, "ink", now)
        m:say(x + em * 1.7 + 8, mid - 3, 13, 0, "ink", s.sky_look, "bold")
        m:say(x + em * 1.7 + 8, mid + 15, 12, 0, "ink", s.sky_today, "book")
    end
    function draw.temps(x, y, w, h, s, have)
        local n = math.min(#have.temps, FIGURES)
        local cols, rows, cw, ch, pad = rooms_grid(w, h, n)
        for i = 1, n do
            local col, row = (i - 1) % cols, (i - 1) // cols
            local cx, cy = x + col * (cw + GAP), y + row * (ch + GAP)
            if s["t" .. i .. "_at"] == "here" then card(cx, cy, cw, ch)
            elseif not m.rules then          -- its empty place
                m:dashes(cx, cy, cw, ch, own.card_r, 1, "ink_dim")
            end
            if m.rules and col > 0 then m:box(cx - GAP / 2, cy - GAP / 2, 0.8, ch + GAP, 0, "edge") end
            local lx, em = cx + math.max(pad, 6), math.min(36, ch - 40)
            local top = cy + (ch - em - 26) / 2
            m:say(lx, top + 9, 11, 0, "ink", have.rooms[i], "book")
            m:say(lx, top + 15 + em * 0.75, em, 0, s["t" .. i] == "--" and "ink_dim" or "ink", s["t" .. i])
            m:say(lx, top + 32 + em * 0.75, 11, 0, "ink_dim", s["t" .. i .. "_note"], "book")
        end
    end
    function draw.music(x, y, w, h, s)
        card(x, y, w, h)
        x, y, w, h = x + PAD, y + PAD, w - 2 * PAD, h - 2 * PAD
        local side = cover_side(w, h)
        if side > 0 then
            m:box(x, y + 3, side, side, own.tile_r or 0, "accent")
            m:box(x, y + 3 + side * 0.55, side, side * 0.45, own.tile_r or 0, "ink_dim")
            m:disc(x + side / 2, y + 3 + side * 0.45, side * 0.22, "surface")
            x, w = x + side + 14, w - side - 14
        end
        m:say(x + 4, y + 16, 14, 0, "ink", s.song ~= "" and s.song or "Music")
        m:say(x + 4, y + 32, 11, 0, "ink_dim", s.room, "book")
        local k, by_y = KEY * 0.9, y + h - KEY * 0.9
        for i = 0, 2 do
            local kx = x + i * (k + 6)
            local ink = i ~= 1 and not m.rules and "ink" or key(kx, by_y, k, k, i == 1 and "primary" or "normal")
            local mx, my = kx + k / 2, by_y + k / 2
            if i == 1 then
                m:box(mx - 5, my - 6, 3.5, 12, 0, ink)
                m:box(mx + 1.5, my - 6, 3.5, 12, 0, ink)
            else
                local d = i == 0 and -1 or 1
                put(7, ink, X(mx - 5 * d), Y(my - 6), X(mx + 4 * d), Y(my), X(mx - 5 * d), Y(my + 6))
                m:box(mx + 4 * d - 1, my - 6, 2, 12, 0, ink)
            end
        end
        local sx, much = x + 3 * (k + 6) + 10, (s.volume or 0) / 100
        local sw = x + w - sx
        if sw > 30 and m.rules then
            for i = 0, 16 do m:box(sx + sw * i / 16, by_y + k / 2 - 5, 0.8, 10, 0, i / 16 <= much and "ink" or "ink_dim") end
        elseif sw > 30 then
            m:box(sx, by_y + k / 2 - 3, sw, 6, 3, "sunk")
            m:box(sx, by_y + k / 2 - 3, math.max(6, sw * much), 6, 3, "accent")
        end
    end
    function draw.ask(x, y, w, h) key(x + KEYS, y + KEYS, w - 2 * KEYS, h - 2 * KEYS, "tonal", "Ask helper") end

    function m:part(id, x, y, w, h, s, have)
        if draw[id] then
            if PARTS[id].open then x, y, w, h = x + OPEN, y + 8, w - 2 * OPEN, h - 16 end
            return draw[id](x, y, w, h, s, have)
        end
        if id:sub(1, 4) == "app:" then
            return key(x + KEYS, y + KEYS, w - 2 * KEYS, h - 2 * KEYS, "normal", PARTS[id].name)
        end
        card(x, y, w, h)                -- a list: its name and rows of it
        m:say(x + PAD + 4, y + PAD + 14, 13, 0, "ink", PARTS[id].name, "bold")
        for i = 1, math.min(6, (h - 2 * PAD - 20) // 20) do
            m:box(x + PAD + 4, y + PAD + 8 + i * 20, (w - 2 * PAD) * 0.6, 4, 2, "sunk")
        end
    end

    function m:bytes()
        local g = tonumber(c.panel:sub(2), 16)
        return "MSHP\1" .. string.char(g >> 16, g >> 8 & 255, g & 255) .. table.concat(shapes)
    end
    return m
end
