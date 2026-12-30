-- What the pictures behind Home's clock are drawn with (scene.lua, room.lua): a drawing of the
-- console's shapes, native/moy_gfx/moy_backdrop.h's records.
--
--   PEN.shape(kind, alpha, up, lo, numbers) -> a shape's bytes: `kind` one of KINDS, `alpha` 0 to 1,
--                its colour from `up` to `lo`, its numbers in shares of the surface
--   PEN.move(n, m) -> what makes the next n shapes move by themselves: `m` names x and y, where they
--                are to begin with, vx and vy, a second's way, sx and sy, the way after which they
--                begin anew (where PEN.still is true none of them moves), and sway, how far to either side, once in `every` seconds, `from` of a round on; and `within`,
--                the box it shows in
--   PEN.ease(a, b, ms) -> the shapes of list `b` (Pen:list) as they come from where `a` has them, evenly in
--                `ms`: one that has another tag, or can't, is there at once, or comes from where Pen:born drew it
--   PEN.drawing(ground, bytes) -> a drawing for ui.pictures.put
--   PEN.new(w, h) -> a pen for a surface that is w x h of its own units. Its verbs append to it:
--                    r(x, y, w, h, corner, c, a)     a rounded rectangle
--                    c(x, y, r, c, a)  e(x, y, rx, ry, c, a)
--                    pie(x, y, r, from, to, c, a)    in degrees, clockwise from the right
--                    p(points, c, a)                 a polygon of 3 to 8, x and y in turn
--                    line, way, leaf, cloud          made of polygons and pies
--                    moving(m, f)                    f's shapes carried along, `m` as PEN.move has it
--                    tagged(t, f)                    f's shapes, which jump when `t` isn't what it was
--                    born(f)                         f's shapes: where those after them come from when they jump
--                    turning(x, y, flat, deg, f)     f(back)'s shapes, on their way round (x, y) by `deg`, the way
--                                                    `flat` as high as wide; f draws them `back` degrees before
--                    hold(n, x, y, f)                f's shapes and unseen ones at (x, y): n in all
--                  a colour is a number, or two of them, the upper and the lower, and a third where
--                  the one goes over into the other at once, 0 to 1; `a` how solid. `square`: its
--                  ellipses and clouds are bricks
--   PEN.leaf(x, y, ang, long, wide, bend) -> a leaf's points
--   PEN.mix(a, b, t), PEN.clamp(v, lo, hi), PEN.dice(seed)

local floor, min, sin, cos, sqrt, pack = math.floor, math.min, math.sin, math.cos, math.sqrt, string.pack

PEN = {}
local function clamp(v, lo, hi) return v < lo and lo or v > hi and hi or v end
local function mix(a, b, t)
    t = clamp(t, 0, 1)
    local out = 0
    for s = 16, 0, -8 do
        local x, y = a >> s & 255, b >> s & 255
        out = out << 8 | floor(x + (y - x) * t + 0.5)
    end
    return out
end
PEN.clamp, PEN.mix = clamp, mix
-- The colours of Moy's room and of his things.
PEN.colours = { WOOD = 0xcf9566, WOOD2 = 0xb57a50, WOOD3 = 0x8e5a40, CREAM = 0xfff4e6, VIOLET = 0x6a5dd8, VIOLET2 = 0x5346bd,
                CORAL = 0xea8468, MUST = 0xeeb04c, SAGE = 0x5fa88c, SAGE2 = 0x3f8874, INK = 0x3b2d57 }

-- Of eight beats each moving thing has its own: how often thing `o`'s has come.
function PEN.slot(beat, o) return (beat + 8 - o) // 8 end

-- The same numbers from a to b every time for a seed (whole numbers here are of 32 bits, and wrap).
function PEN.dice(s)
    return function(a, b)
        s = (s ~ s >> 15) * 0x85ebca77 + 0x9e3779b9
        local z = (s ~ s >> 16) * 0x21f0aaad
        z = (z ~ z >> 15) * 0x735a2d97
        return a + (b - a) * (((z ~ z >> 15) >> 8) / 0x1000000)
    end
end

local KINDS = { fill = 0, circle = 2, ellipse = 3, rrect = 4, pie = 5, wave = 6, poly = 7 }
local ONE, TWO = {}, {}                 -- a shape's layout by how many numbers it has
for n = 0, 16 do
    ONE[n] = "<BBBBBBi2BBB" .. ("i2"):rep(n)
    TWO[n] = "<BBBBBBi2BBBi2BBB" .. ("i2"):rep(n)
end

-- `at`: whole thousandths. `step`: where the upper colour goes over into the lower at once, 0 to 1.
local function record(kind, alpha, up, lo, at, step)
    local n = #at
    alpha = floor(alpha * 255)
    if up == lo then
        return pack(ONE[n], kind, 0, 0, alpha, 1, n, 0, up >> 16, up >> 8 & 255, up & 255, table.unpack(at))
    end
    step = step and floor(step * 1000)
    return pack(TWO[n], kind, 3, 0, alpha, 2, n, step or 0, up >> 16, up >> 8 & 255, up & 255,
                step or 1000, lo >> 16, lo >> 8 & 255, lo & 255, table.unpack(at))
end

function PEN.shape(kind, alpha, up, lo, numbers)
    local at = {}
    for i, v in ipairs(numbers) do at[i] = floor(clamp(v, -2, 3) * 1000 + 0.5) end
    return record(KINDS[kind], alpha, up, lo, at)
end
function PEN.move(n, m)
    local at = { n }
    if PEN.still then m = { x = m.x, y = m.y, within = m.within } end
    for i, k in ipairs({ "x", "y", "vx", "vy", "sx", "sy", "sway" }) do
        at[i + 1] = floor(clamp((m[k] or 0) * (k:sub(1, 1) == "v" and 10000 or 1000), -32000, 32000) + 0.5)
    end
    at[9], at[10] = floor(min(m.every or 0, 3200) * 10 + 0.5), floor((m.from or 0) % 1 * 1000)
    for i = 1, 4 do at[10 + i] = m.within and floor(m.within[i] * 1000 + 0.5) or 0 end
    return record(9, 0, 0, 0, at)
end
local function shift(numbers) return record(10, 0, 0, 0, numbers) end
function PEN.ease(a, b, ms)
    local out, i, n = {}, 1, #b
    if #a ~= n then return table.concat(b) end
    while i <= n do
        local t = b.turns[i]
        if t then
            out[#out + 1] = shift({ t.n, ms, t[1], t[2], t[3], t[4] })
            for k = i, i + t.n - 1 do out[#out + 1] = b[k] end
            i = i + t.n
        else
            local to = i
            while to < n and not b.turns[to + 1] do to = to + 1 end
            out[#out + 1] = shift({ to - i + 1, ms, 0, 0, 0, 0 })
            for k = i, to do
                local from, there = a[k], b[k]
                if a.tags[k] ~= b.tags[k] or from:byte(1) ~= there:byte(1) or from:sub(5, 6) ~= there:sub(5, 6) then
                    from = b.births[k] or there
                end
                out[#out + 1] = from
                out[#out + 1] = there
            end
            i = to + 1
        end
    end
    return table.concat(out)
end
function PEN.drawing(g, bytes)
    return "MSHP\1" .. string.char(g >> 16, g >> 8 & 255, g & 255) .. bytes
end

local Pen = {}
Pen.__index = Pen
function PEN.new(w, h) return setmetatable({ kx = 1000 / w, ky = 1000 / h, tags = {}, births = {}, turns = {} }, Pen) end

-- Shape `kind`, its numbers in the surface's units. While the pen holds, it only keeps them (`let`
-- gives them back and it writes again); `paint`, where it has one, says another colour for each.
local CODE = { r = 4, c = 2, e = 3, pie = 5, p = 7 }
local DOWN = { r = { false, true, false, true, true }, c = { false, true, true }, e = { false, true, false, true }, pie = { false, true, true } }
function Pen:put(kind, c, a, at)
    a = a or 1
    if self.held then
        self.held[#self.held + 1] = { kind = kind, c = c, a = a, at = at, tag = self.tag }
        return
    end
    if self.paint then c, a = self.paint(kind, c, a) end
    local kx, ky, down = self.kx, self.ky, DOWN[kind]
    for i = 1, #at do
        local v = at[i]
        if down then
            if kind ~= "pie" or i < 4 then v = v * (down[i] and ky or kx) end
        else
            v = v * (i % 2 == 1 and kx or ky)
        end
        at[i] = floor((v < -2000 and -2000 or v > 3000 and 3000 or v) + 0.5)
    end
    local up, lo, step = c, c, nil
    if type(c) == "table" then up, lo, step = c[1], c[2], c[3] end
    self[#self + 1] = record(CODE[kind], a, up, lo, at, step)
    self.tags[#self] = self.tag
end
function Pen:hold_back() self.held = {} end
function Pen:let()
    local held = self.held
    self.held = nil
    return held
end
function Pen:count() return self.held and #self.held or #self end

function Pen:r(x, y, w, h, q, c, a) self:put("r", c, a, { x, y, w, h, q }) end
function Pen:c(x, y, r, c, a) self:put("c", c, a, { x, y, r }) end
function Pen:e(x, y, rx, ry, c, a)
    if self.square then return self:put("r", c, a, { x - rx * .9, y - ry * .9, rx * 1.8, ry * 1.8, min(rx, ry) * .3 }) end
    self:put("e", c, a, { x, y, rx, ry })
end
function Pen:pie(x, y, r, from, to, c, a) self:put("pie", c, a, { x, y, r, from, to }) end
function Pen:p(points, c, a) self:put("p", c, a, table.move(points, 1, #points, 1, {})) end

function Pen:line(x0, y0, x1, y1, w, c, a)
    local l = sqrt((x1 - x0) ^ 2 + (y1 - y0) ^ 2)
    if l == 0 then l = 1 end
    local x, y = -(y1 - y0) / l * w / 2, (x1 - x0) / l * w / 2
    self:p({ x0 + x, y0 + y, x1 + x, y1 + y, x1 - x, y1 - y, x0 - x, y0 - y }, c, a)
end

-- A leaf that grows from (x, y) at `ang`, `len` long, and bends.
local ALONG = { 0, .2, .5, .8, 1 }
function PEN.leaf(x, y, ang, len, wide, bend)
    local at = {}
    for i, t in ipairs(ALONG) do
        local a = ang + bend * t
        local o = t % 1 ~= 0 and sin(math.pi * t ^ .75) * wide / 2 or 0
        local cx, cy = x + cos(a) * len * t, y + sin(a) * len * t
        at[2 * i - 1], at[2 * i] = cx - sin(a) * o, cy + cos(a) * o
        if o > 0 then at[19 - 2 * i], at[20 - 2 * i] = cx + sin(a) * o, cy - cos(a) * o end
    end
    return at
end
function Pen:leaf(x, y, ang, len, wide, c, bend) self:p(PEN.leaf(x, y, ang, len, wide, bend), c) end

-- A band through `p`, points { x, y }, from w0 to w1 wide, `n` straight pieces between two of them;
-- `a` may name how solid each three pieces are.
function Pen:way(p, w0, w1, c, a, n)
    local m, l = #p, {}
    for i = 1, m - 1 do
        local p0, p1, p2, p3 = p[i - 1] or p[1], p[i], p[i + 1], p[i + 2] or p[m]
        for j = 0, n - 1 do
            local t, z = j / n, {}
            for k = 1, 2 do
                local e, f, g, h = p0[k], p1[k], p2[k], p3[k]
                z[k] = .5 * (2 * f + (g - e) * t + (2 * e - 5 * f + 4 * g - h) * t * t + (3 * f - e - 3 * g + h) * t * t * t)
            end
            l[#l + 1] = z
        end
    end
    l[#l + 1] = p[m]
    local last, one, two = #l, {}, {}
    for i, q in ipairs(l) do
        local u, v = l[i + 1] or q, l[i - 1] or q
        local dx, dy = u[1] - v[1], u[2] - v[2]
        local d = sqrt(dx * dx + dy * dy)
        if d == 0 then d = 1 end
        local w = (w0 + (w1 - w0) * (i - 1) / last) / 2
        one[i] = { q[1] - dy / d * w, q[2] + dx / d * w }
        two[i] = { q[1] + dy / d * w, q[2] - dx / d * w }
    end
    for i = 1, last - 1, 3 do
        local to, at = math.min(i + 3, last), {}
        for j = i, to do at[#at + 1], at[#at + 2] = one[j][1], one[j][2] end
        for j = to, i, -1 do at[#at + 1], at[#at + 2] = two[j][1], two[j][2] end
        self:p(at, c, type(a) == "table" and a[(i + 2) // 3] or a)
    end
end

function Pen:cloud(x, y, k, c, foot)
    if self.square then                         -- of bricks: two rows, their studs, a darker foot
        self:r(x - 74 * k, y - 20 * k, 148 * k, 20 * k, 3 * k, { c, foot, .8 })
        self:r(x - 46 * k, y - 42 * k, 84 * k, 24 * k, 3 * k, c)
        for _, at in ipairs({ { -66, -26 }, { 46, -26 }, { -34, -48 }, { 8, -48 } }) do
            self:r(x + at[1] * k, y + at[2] * k, 20 * k, 9 * k, 2 * k, c)
        end
        return
    end
    self:pie(x - 58 * k, y, 24 * k, 180, 360, { c, foot })
    self:pie(x - 16 * k, y, 42 * k, 180, 360, { c, foot })
    self:pie(x + 34 * k, y, 32 * k, 180, 360, { c, foot })
    self:pie(x + 70 * k, y, 19 * k, 180, 360, { c, foot })
    self:r(x - 82 * k, y - 5 * k, 171 * k, 6 * k, 3 * k, foot)
end

function Pen:moving(m, f)
    local at, kx, ky, own = #self + 1, self.kx / 1000, self.ky / 1000, {}
    local win = self.within             -- (x, y, w, h: what moves shows in it alone)
    if win then own.within = { win[1] * kx, win[2] * ky, (win[1] + win[3]) * kx, (win[2] + win[4]) * ky } end
    for k, v in pairs(m) do own[k] = v * ((k == "y" or k == "vy" or k == "sy") and ky or (k == "every" or k == "from") and 1 or kx) end
    self[at] = ""
    f()
    self[at] = PEN.move(#self - at, own)
end

function Pen:tagged(t, f)
    local was = self.tag
    self.tag = t
    f()
    self.tag = was
end
function Pen:born(f)
    if self.held then return end
    local at = #self
    f()
    for i = #self, at + 1, -1 do self.births[i], self[i], self.tags[i] = self[i], nil, nil end
end
function Pen:turning(x, y, flat, deg, f)
    if self.held or not self.eases then return f(0) end
    local at = #self
    f(deg)
    self.turns[at + 1] = { n = #self - at, floor(x * self.kx + .5), floor(y * self.ky + .5),
                           floor(flat * 1000 + .5), floor(deg * 10 + .5) }
end

function Pen:hold(n, x, y, f)
    local want = self:count() + n
    if f then f() end
    while self:count() < want do self:c(x, y, 0, 0, 0) end
end

-- Its shapes as a list, and the pen empty again.
function Pen:list()
    local out = { tags = self.tags, births = self.births, turns = self.turns }
    for i = #self, 1, -1 do out[i], self[i] = self[i], nil end
    self.tags, self.births, self.turns = {}, {}, {}
    return out
end

-- Its shapes as one text, and the pen empty again.
function Pen:take()
    local bytes = table.concat(self)
    for i = #self, 1, -1 do self[i], self.tags[i] = nil, nil end
    return bytes
end
