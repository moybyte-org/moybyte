-- What the pictures behind Home's clock are drawn with (scene.lua, room.lua): a drawing of the
-- console's shapes, native/moy_gfx/moy_backdrop.h's records.
--
--   PEN.shape(kind, alpha, up, lo, numbers) -> a shape's bytes: `kind` one of KINDS, `alpha` 0 to 1,
--                its colour from `up` to `lo`, its numbers in shares of the surface
--   PEN.drawing(ground, bytes) -> a drawing for ui.pictures.put
--   PEN.new(w, h) -> a pen for a surface that is w x h of its own units. Its verbs append to it:
--                    r(x, y, w, h, corner, c, a)     a rounded rectangle
--                    c(x, y, r, c, a)  e(x, y, rx, ry, c, a)
--                    pie(x, y, r, from, to, c, a)    in degrees, clockwise from the right
--                    p(points, c, a)                 a polygon of 3 to 8, x and y in turn
--                    line, way, leaf, cloud          made of polygons and pies
--                    hold(n, x, y, f)                f's shapes and unseen ones at (x, y): n in all
--                  a colour is a number, or two of them, the upper and the lower; `a` how solid
--   PEN.mix(a, b, t), PEN.clamp(v, lo, hi), PEN.dice(seed)

local floor, sin, cos, sqrt, pack = math.floor, math.sin, math.cos, math.sqrt, string.pack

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

-- `at`: whole thousandths.
local function record(kind, alpha, up, lo, at)
    local n = #at
    alpha = floor(alpha * 255)
    if up == lo then
        return pack(ONE[n], kind, 0, 0, alpha, 1, n, 0, up >> 16, up >> 8 & 255, up & 255, table.unpack(at))
    end
    return pack(TWO[n], kind, 3, 0, alpha, 2, n, 0, up >> 16, up >> 8 & 255, up & 255,
                1000, lo >> 16, lo >> 8 & 255, lo & 255, table.unpack(at))
end

function PEN.shape(kind, alpha, up, lo, numbers)
    local at = {}
    for i, v in ipairs(numbers) do at[i] = floor(clamp(v, -2, 3) * 1000 + 0.5) end
    return record(KINDS[kind], alpha, up, lo, at)
end
function PEN.drawing(g, bytes)
    return "MSHP\1" .. string.char(g >> 16, g >> 8 & 255, g & 255) .. bytes
end

local Pen = {}
Pen.__index = Pen
function PEN.new(w, h) return setmetatable({ kx = 1000 / w, ky = 1000 / h }, Pen) end

local function put(pen, kind, c, a, at)
    for i = 1, #at do at[i] = floor(clamp(at[i], -2000, 3000) + 0.5) end
    local up, lo = c, c
    if type(c) == "table" then up, lo = c[1], c[2] end
    pen[#pen + 1] = record(kind, a or 1, up, lo, at)
end
function Pen:r(x, y, w, h, q, c, a)
    local kx, ky = self.kx, self.ky
    put(self, 4, c, a, { x * kx, y * ky, w * kx, h * ky, q * ky })
end
function Pen:c(x, y, r, c, a) put(self, 2, c, a, { x * self.kx, y * self.ky, r * self.ky }) end
function Pen:e(x, y, rx, ry, c, a) put(self, 3, c, a, { x * self.kx, y * self.ky, rx * self.kx, ry * self.ky }) end
function Pen:pie(x, y, r, from, to, c, a) put(self, 5, c, a, { x * self.kx, y * self.ky, r * self.ky, from, to }) end
function Pen:p(points, c, a)
    local kx, ky, at = self.kx, self.ky, {}
    for i = 1, #points, 2 do at[i], at[i + 1] = points[i] * kx, points[i + 1] * ky end
    put(self, 7, c, a, at)
end

function Pen:line(x0, y0, x1, y1, w, c, a)
    local l = sqrt((x1 - x0) ^ 2 + (y1 - y0) ^ 2)
    if l == 0 then l = 1 end
    local x, y = -(y1 - y0) / l * w / 2, (x1 - x0) / l * w / 2
    self:p({ x0 + x, y0 + y, x1 + x, y1 + y, x1 - x, y1 - y, x0 - x, y0 - y }, c, a)
end

-- A leaf that grows from (x, y) at `ang`, `len` long, and bends.
local ALONG = { 0, .2, .5, .8, 1 }
function Pen:leaf(x, y, ang, len, wide, c, bend)
    local at = {}
    for i, t in ipairs(ALONG) do
        local a = ang + bend * t
        local o = t % 1 ~= 0 and sin(math.pi * t ^ .75) * wide / 2 or 0
        local cx, cy = x + cos(a) * len * t, y + sin(a) * len * t
        at[2 * i - 1], at[2 * i] = cx - sin(a) * o, cy + cos(a) * o
        if o > 0 then at[19 - 2 * i], at[20 - 2 * i] = cx + sin(a) * o, cy - cos(a) * o end
    end
    self:p(at, c)
end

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
    self:pie(x - 58 * k, y, 24 * k, 180, 360, { c, foot })
    self:pie(x - 16 * k, y, 42 * k, 180, 360, { c, foot })
    self:pie(x + 34 * k, y, 32 * k, 180, 360, { c, foot })
    self:pie(x + 70 * k, y, 19 * k, 180, 360, { c, foot })
    self:r(x - 82 * k, y - 5 * k, 171 * k, 6 * k, 3 * k, foot)
end

function Pen:hold(n, x, y, f)
    local want = #self + n
    if f then f() end
    while #self < want do self:c(x, y, 0, 0, 0) end
end

-- Its shapes as one text, and the pen empty again.
function Pen:take()
    local bytes = table.concat(self)
    for i = #self, 1, -1 do self[i] = nil end
    return bytes
end
