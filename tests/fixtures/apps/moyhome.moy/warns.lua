-- The sensors that warn: water where none should be, smoke, gas and carbon
-- monoxide. A warning stands from the sensor's first word of it until that
-- sensor says it is over: seen by a person it is only quieter, and a sensor
-- that falls silent takes none back.
--
--   Warns(o)       o.raise(told), a warning nobody has seen, `told` where somebody was told of it
--                  before; o.calm(), none is left
--   w.heard(it)    a "warns" item of the source, `it.told` how far it is known already
--   w.seen(ids)    a person read these
--   w.on           the items that warn, the oldest first
--   w.known        the ids that warn, each "told" or "seen"
--   w.line(it)     "Water: Kitchen sink"
--   w.word(it)     how the sensor is, in two words

function Warns(o)
    local W, unseen = { on = {}, known = {} }, {}
    function W.heard(it)
        local at
        for i, other in ipairs(W.on) do if other.id == it.id then at = i end end
        if it.there and not it.on then
            unseen[it.id], W.known[it.id] = nil, nil
            if at then table.remove(W.on, at) end
            if at and next(unseen) == nil then o.calm() end
        elseif it.on and not at then
            local was = it.told or W.known[it.id]
            W.on[#W.on + 1] = it
            if was == "seen" then return end
            unseen[it.id], W.known[it.id] = true, "told"
            o.raise(was == "told")
        end
    end
    function W.seen(ids)
        for _, id in ipairs(ids) do
            if unseen[id] then unseen[id], W.known[id] = nil, "seen" end
        end
    end
    function W.waits() return next(unseen) ~= nil end
    function W.line(it) return it.of .. ": " .. it.name end
    function W.word(it)
        if it.on then return it.of .. "!" end
        return it.there and "All well" or "Not there now"
    end
    return W
end
