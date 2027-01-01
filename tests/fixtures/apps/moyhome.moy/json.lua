-- JSON read and written: JSON.read(text) -> value, or nil and why. A null
-- reads as nil, an object as a table of its keys, a list as a sequence.
-- JSON.nulls[object]: the names in it that were null, nil where none was.
-- JSON.each(keep) -> feed(piece): a list of objects read as it comes, however
-- long: `keep` is called with each object, whole, and only one is held.
-- JSON.slowly(fn, ...) -> step: fn(...), whose reading is cut into short calls, a service's: step()
-- answers false until it is through, then true and what fn does.

JSON = { nulls = setmetatable({}, { __mode = "k" }) }

local ESC = { b = "\b", f = "\f", n = "\n", r = "\r", t = "\t" }

local function utf8_of(u)
    if u < 0x80 then return string.char(u) end
    if u < 0x800 then return string.char(0xc0 + u // 64, 0x80 + u % 64) end
    if u < 0x10000 then return string.char(0xe0 + u // 4096, 0x80 + u // 64 % 64, 0x80 + u % 64) end
    return string.char(0xf0 + u // 262144, 0x80 + u // 4096 % 64, 0x80 + u // 64 % 64, 0x80 + u % 64)
end

local function str(s, i)            -- `i` past the opening quote
    local out = {}
    while true do
        local j = s:find('["\\]', i)
        if not j then error("a text that never ends", 0) end
        out[#out + 1] = s:sub(i, j - 1)
        if s:byte(j) == 34 then return table.concat(out), j + 1 end
        local c = s:sub(j + 1, j + 1)
        i = j + 2
        if c == "u" then
            local u = tonumber(s:sub(i, i + 3), 16) or 0xfffd
            i = i + 4
            if u >= 0xd800 and u < 0xdc00 then
                local lo = s:match("^\\u(%x%x%x%x)", i)
                lo = lo and tonumber(lo, 16) or 0
                if lo >= 0xdc00 and lo < 0xe000 then
                    u = 0x10000 + (u - 0xd800) * 0x400 + lo - 0xdc00
                    i = i + 6
                else
                    u = 0xfffd
                end
            end
            out[#out + 1] = utf8_of(u)
        else
            out[#out + 1] = ESC[c] or c
        end
    end
end

local value
local PART = 256                    -- characters a step of JSON.slowly reads
local mark = math.huge              -- where the next step begins

local function skip(s, i) return s:find("[^ \t\r\n]", i) or #s + 1 end

local function object(s, i, depth)
    local t = {}
    i = skip(s, i)
    if s:byte(i) == 125 then return t, i + 1 end
    while true do
        if s:byte(i) ~= 34 then error("a name expected at " .. i, 0) end
        local k
        k, i = str(s, i + 1)
        i = skip(s, i)
        if s:byte(i) ~= 58 then error("a colon expected at " .. i, 0) end
        t[k], i = value(s, i + 1, depth)
        if t[k] == nil then
            local none = JSON.nulls[t] or {}
            none[#none + 1], JSON.nulls[t] = k, none
        end
        i = skip(s, i)
        local c = s:byte(i)
        if c == 125 then return t, i + 1 end
        if c ~= 44 then error("a comma expected at " .. i, 0) end
        i = skip(s, i + 1)
    end
end

local function list(s, i, depth)
    local t, n = {}, 0
    i = skip(s, i)
    if s:byte(i) == 93 then return t, i + 1 end
    while true do
        n = n + 1
        t[n], i = value(s, i, depth)
        i = skip(s, i)
        local c = s:byte(i)
        if c == 93 then return t, i + 1 end
        if c ~= 44 then error("a comma expected at " .. i, 0) end
        i = i + 1
    end
end

function value(s, i, depth)
    i = skip(s, i)
    if i > mark then
        mark = i + PART
        coroutine.yield()
    end
    local c = s:byte(i)
    if depth > 24 then error("too deep", 0) end
    if c == 34 then return str(s, i + 1) end
    if c == 123 then return object(s, i + 1, depth + 1) end
    if c == 91 then return list(s, i + 1, depth + 1) end
    if s:find("^true", i) then return true, i + 4 end
    if s:find("^false", i) then return false, i + 5 end
    if s:find("^null", i) then return nil, i + 4 end
    local n, j = s:match("^(%-?%d+%.?%d*[eE]?[+-]?%d*)()", i)
    if not n then error("nothing readable at " .. i, 0) end
    return tonumber(n), j
end

function JSON.read(s)
    if mark < math.huge then mark = PART end
    local ok, got, i = pcall(value, s, 1, 0)
    if not ok then return nil, got end
    if skip(s, i) <= #s then return nil, "more after the end" end
    return got
end

function JSON.slowly(fn, ...)
    local co, at, args = coroutine.create(fn), PART, table.pack(...)
    return function()
        mark = at
        local ok, got, why = coroutine.resume(co, table.unpack(args, 1, args.n))
        at, mark = mark, math.huge
        if not ok then error(got, 0) end
        if coroutine.status(co) == "dead" then return true, got, why end
        return false
    end
end

function JSON.text(v)
    local t = type(v)
    if t == "string" then
        return '"' .. v:gsub('[%c"\\]', function(c)
            return ("\\u%04x"):format(c:byte())
        end) .. '"'
    elseif t == "table" then
        local out = {}
        if #v > 0 then
            for i, x in ipairs(v) do out[i] = JSON.text(x) end
            return "[" .. table.concat(out, ",") .. "]"
        end
        for k, x in pairs(v) do out[#out + 1] = JSON.text(k) .. ":" .. JSON.text(x) end
        table.sort(out)
        return "{" .. table.concat(out, ",") .. "}"
    end
    return tostring(v)
end

function JSON.each(keep)
    local held, depth, quoted, skipping = {}, 0, false, false
    return function(s)
        local from, i = depth > 0 and 1 or nil, 1
        if skipping then i, skipping = 2, false end
        while true do
            local j = s:find(quoted and '["\\]' or '["{}]', i)
            if not j then break end
            local c = s:byte(j)
            i = j + 1
            if c == 92 then
                if j == #s then skipping = true end
                i = j + 2
            elseif c == 34 then
                quoted = not quoted
            elseif c == 123 then
                if depth == 0 then from = j end
                depth = depth + 1
            else
                depth = depth - 1
                if depth == 0 then
                    held[#held + 1] = s:sub(from, j)
                    local got = JSON.read(table.concat(held))
                    held, from = {}, nil
                    if got then keep(got) end
                end
            end
        end
        if from then held[#held + 1] = s:sub(from) end
    end
end
